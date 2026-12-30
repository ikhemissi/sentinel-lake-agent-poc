"""The Sentinel investigation agent as a Foundry hosted agent (Microsoft Agent Framework). Its tools are those of the
Sentinel MCP server (ADR-0005, services/mcp-server/mcp_server.py), called with the agent's own identity (ADR-0002):
the agent sends its own Azure Resource Manager, Log Analytics and Graph tokens with each call, and the server queries
the Analytics tier or the lake (ADR-0001) with them. The model is called in Foundry with the same identity."""

import asyncio
import logging
import os
from collections.abc import AsyncIterator
from dataclasses import dataclass
from functools import cache
from pathlib import Path

from agent_framework import (
    Agent,
    ChatContext,
    ChatResponseUpdate,
    FunctionInvocationConfiguration,
    MCPStreamableHTTPTool,
    ResponseStream,
    SkillsProvider,
    chat_middleware,
)
from agent_framework.foundry import FoundryChatClient, ResponsesHostServer, ResponsesRequest
from agent_framework.observability import enable_instrumentation
from azure.identity import DefaultAzureCredential
from azure.monitor.opentelemetry import configure_azure_monitor

INSTRUCTIONS = """You are a security analyst's assistant investigating Microsoft Sentinel incidents.
- If one of your skills matches the incident or question, load it first and follow it.
- Analytics first: incidents, alerts and the Analytics-tier tables. When that evidence doesn't explain what happened,
  call expand_to_lake for the host, user, domain or IP, and give the reason.
- Use list_tables to find tables (their descriptions say what they hold); use run_query to query them in KQL. You
  choose the table and the query; the tool decides whether it runs on the Analytics tier or the data lake, and tells
  you which, and why. Read the table and column descriptions returned with the rows.
- Keep queries small: project the columns you need, use take or summarize.
- In your answer, say for each piece of evidence which tier it came from. Quote scripts and command lines exactly.
- If a query fails or returns nothing, say so; never invent evidence."""


# The MCP server's contract (ADR-0005): the agent sends its own token for each Sentinel audience in these headers.
# The server defines the same names (services/mcp-server/sentinel_tools/pass_through.py); tests/contracts checks they
# match.
TOKEN_HEADERS = {
    "https://management.azure.com/.default": "x-sentinel-arm-token",
    "https://api.loganalytics.io/.default": "x-sentinel-loganalytics-token",
    "https://graph.microsoft.com/.default": "x-sentinel-graph-token",
}


@cache
def credential() -> DefaultAzureCredential:
    return DefaultAzureCredential()


def get_token(scope: str) -> str:
    return credential().get_token(scope).token


def mcp_server_headers(_run_arguments: dict) -> dict[str, str]:
    """A token for the MCP server, and the agent's own tokens for the server to pass on. The credential caches tokens,
    so the headers change only when a token is renewed: then the tool reconnects with the new set."""
    headers = {"Authorization": f"Bearer {get_token(os.environ['MCP_SERVER_AUDIENCE'] + '/.default')}"}
    for scope, header in TOKEN_HEADERS.items():
        headers[header] = get_token(scope)
    return headers


def sentinel_tools() -> MCPStreamableHTTPTool:
    return MCPStreamableHTTPTool(
        name="sentinel",
        url=os.environ["MCP_SERVER_URL"],
        header_provider=mcp_server_headers,
        load_prompts=False,
        # A lake expansion runs several lake queries in a row; the default (30 s) is shorter than one slow query.
        request_timeout=300,
    )


# One run made 87 tool calls and hit the model's token rate limit (experiment 04, GOTCHAS G28): bound every run.
# When a limit is reached, the framework stops calling tools and asks the model to answer with what it has.
# A foreground request has about 300 s in total (experiments 09 and 12, GOTCHAS G43; a background response doesn't); a
# lower limit here didn't help, because it isn't checked while a model call waits on rate-limit retries.
RUN_LIMITS = FunctionInvocationConfiguration(max_function_calls=30, max_duration_seconds=300)
# The OpenAI SDK retries 429s twice by default, honouring Retry-After (about 5 to 10 s each). With 5 concurrent runs on
# a 50k tokens-per-minute deployment, 6 retries (about 50 s) weren't enough for one run in 5 (experiment 09).
MODEL_MAX_RETRIES = 12


# With BACKGROUND_RECOVERY, a model call is a background job of the model service: the host submits it once, then
# polls it with no input. A rate-limited job ends "failed" instead of answering HTTP 429, so the SDK doesn't retry it
# and the run ended with an empty answer (G49). The middleware remembers what each job was submitted with and, when a
# poll finds it rate-limited, submits the same input again; the host then polls the new job (experiment 13).
RATE_LIMITED_JOB_RETRY_DELAYS_SECONDS = (10, 20, 30, 45, 60, 60, 60, 60, 60, 60, 60, 60)

logger = logging.getLogger("sentinel-investigator")


@dataclass
class SubmittedModelJob:
    messages: list
    options: dict
    retries: int = 0


# Jobs still running, by job id. Kept in memory: after a restart, recovery re-runs the turn from the start anyway.
submitted_model_jobs: dict[str, SubmittedModelJob] = {}


def job_id(response) -> str | None:
    raw = getattr(response, "raw_representation", None)
    return getattr(raw, "id", None)


def is_running_job(response) -> bool:
    return getattr(response, "continuation_token", None) is not None


def is_rate_limited_job(response) -> bool:
    """A background model job that the model service ended on its token rate limit."""
    raw = getattr(response, "raw_representation", None)
    error = getattr(raw, "error", None)
    return getattr(raw, "status", None) == "failed" and getattr(error, "code", None) == "rate_limit_exceeded"


def remember_if_running(response, job: SubmittedModelJob) -> None:
    if is_running_job(response) and job_id(response):
        submitted_model_jobs[job_id(response)] = job


async def call_model_with_job_retries(context: ChatContext, call_next) -> None:
    options = dict(context.options or {})
    is_poll = "continuation_token" in options
    submission = None if is_poll else SubmittedModelJob(list(context.messages), options)
    await call_next()
    if submission is not None:
        remember_if_running(context.result, submission)
    while is_rate_limited_job(context.result):
        job = submitted_model_jobs.pop(job_id(context.result), None) or submission
        if job is None or job.retries >= len(RATE_LIMITED_JOB_RETRY_DELAYS_SECONDS):
            return
        delay = RATE_LIMITED_JOB_RETRY_DELAYS_SECONDS[job.retries]
        job.retries += 1
        logger.warning("Model job rate-limited; submitting it again in %s s (retry %s)", delay, job.retries)
        await asyncio.sleep(delay)
        context.messages = list(job.messages)
        context.options = {name: value for name, value in job.options.items() if name != "continuation_token"}
        await call_next()
        remember_if_running(context.result, job)
    if is_poll and not is_running_job(context.result):
        submitted_model_jobs.pop(job_id(context.result) or "", None)


@chat_middleware
async def call_model_without_streaming(context: ChatContext, call_next) -> None:
    """The hosting server always streams, but a streamed model call reports the token rate limit as an error event
    inside an HTTP 200 stream, which the SDK doesn't retry: concurrent runs failed (experiment 09, GOTCHAS G42).
    Without streaming, the limit is an HTTP 429 with Retry-After, retried MODEL_MAX_RETRIES times; a rate-limited
    background job is resubmitted (G49)."""
    if not context.stream:
        await call_model_with_job_retries(context, call_next)
        return
    context.stream = False
    await call_model_with_job_retries(context, call_next)
    response = context.result
    context.stream = True
    context.result = ResponseStream(replay(response.to_updates()), finalizer=lambda _updates: response)


async def replay(updates: list[ChatResponseUpdate]) -> AsyncIterator[ChatResponseUpdate]:
    for update in updates:
        yield update


# Investigation playbooks per incident type (ADR-0006): text only, no scripts; loaded by the model when it needs one.
SKILLS_FOLDER = Path(__file__).parent / "skills"


def investigation_skills() -> SkillsProvider:
    # A hosted agent has no one to approve tool calls: the two read-only skill tools run without approval.
    return SkillsProvider.from_paths(
        SKILLS_FOLDER,
        script_extensions=(),
        disable_load_skill_approval=True,
        disable_read_skill_resource_approval=True,
    )


def create_agent(request: ResponsesRequest | None = None) -> Agent:
    """One agent per request; the hosting server passes the request, which the agent doesn't need."""
    model = FoundryChatClient(
        project_endpoint=os.environ["FOUNDRY_PROJECT_ENDPOINT"],
        model=os.environ["FOUNDRY_MODEL"],
        credential=credential(),
        function_invocation_configuration=RUN_LIMITS,
    )
    model.client = model.client.with_options(max_retries=MODEL_MAX_RETRIES)
    return Agent(
        client=model,
        name="sentinel-investigator",
        instructions=INSTRUCTIONS,
        tools=[sentinel_tools()],
        context_providers=[investigation_skills()],
        middleware=[call_model_without_streaming],
    )


def hosting_options() -> dict:
    """BACKGROUND_RECOVERY=true lets a stored background response be re-run after its session's compute stops (a crash,
    a stop, a redeploy). The host allows it only when the model service owns the history and the background work, so
    both switch to "inference_service" with it (Agent Framework hosting migration guide, experiment 13). Off by default:
    in that mode a model call that hits the token rate limit fails without retry and the answer comes back empty (G49)."""
    if os.environ.get("BACKGROUND_RECOVERY") != "true":
        return {}
    return {
        "history_source": "inference_service",
        "background_source": "inference_service",
        "background_recovery": True,
    }


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    # Application Insights accepts only Entra-authenticated telemetry: export with the agent identity. Keep every trace:
    # the default rate-limited sampler dropped the agent, model and tool spans (experiment 03, GOTCHAS G26).
    configure_azure_monitor(
        connection_string=os.environ["APPLICATIONINSIGHTS_CONNECTION_STRING"],
        credential=credential(),
        sampling_ratio=1.0,
    )
    # Spans for the agent, its model calls and tool calls, without message content (prompts hold security evidence).
    # TELEMETRY_SENSITIVE_DATA=true is for diagnosis only: the hosting layer then logs the model error behind a failed
    # response (otherwise only its type), and the spans also record prompts and answers.
    enable_instrumentation(enable_sensitive_data=os.environ.get("TELEMETRY_SENSITIVE_DATA") == "true")
    # Telemetry is configured above: the hosting server must not configure a second exporter. The Agent Framework host
    # no longer has its own switch for it (1.0.0rc), so it goes to the AgentServer SDK underneath.
    server = ResponsesHostServer(
        create_agent, **hosting_options(), agent_server_kwargs={"configure_observability": None}
    )
    server.run()


if __name__ == "__main__":
    main()
