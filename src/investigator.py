"""The Sentinel investigation agent as a Foundry hosted agent: the thin adapter between Microsoft Agent Framework and the
framework-free tools of sentinel_agent (ADR-0004). Every call uses the agent's own identity (ADR-0002): the model in
Foundry, the Analytics tier through the Log Analytics query API, the lake through Graph advanced hunting (ADR-0001)."""

import asyncio
import json
import logging
import os
import time
from functools import cache

from agent_framework import Agent, FunctionInvocationConfiguration, tool
from agent_framework.foundry import FoundryChatClient
from agent_framework.observability import enable_instrumentation
from agent_framework_foundry_hosting import ResponsesHostServer
from azure.identity import DefaultAzureCredential
from azure.monitor.opentelemetry import configure_azure_monitor

from sentinel_agent.investigation import InvestigationTools
from sentinel_agent.query import Tier
from sentinel_agent.query_tools import AnalyticsTool, LakeHuntingTool
from sentinel_agent.table_catalog import load_catalog
from sentinel_agent.tier_router import TierRouter

INSTRUCTIONS = """You are a security analyst's assistant investigating Microsoft Sentinel incidents.
- Start from the incident: query SecurityIncident (and SecurityAlert for its alerts), then the events behind it.
- Analytics first: incidents, alerts and the Analytics-tier tables. When that evidence doesn't explain what happened
  (where a process connected, what a script contained, what else the host or user did), call expand_to_lake for the
  main host and user, then for any domain or IP you found, and give the reason. Query a lake table directly with
  run_query only for a follow-up the expansion's rows don't answer.
- Use list_tables to find tables; use run_query to query them in KQL. You choose the table and the query; the tool
  decides whether it runs on the Analytics tier or the data lake, and tells you which, and why.
- Keep queries small: project the columns you need, use take or summarize.
- In your answer, say for each piece of evidence which tier it came from. Quote scripts and command lines exactly.
- If a query fails or returns nothing, say so; never invent evidence."""
logger = logging.getLogger("sentinel_investigator")


@cache
def credential() -> DefaultAzureCredential:
    return DefaultAzureCredential()


def get_token(scope: str) -> str:
    return credential().get_token(scope).token


# The table catalogue is reloaded after this delay, so new tables and tier changes reach a running container.
CATALOG_REFRESH_SECONDS = 600
_tools: InvestigationTools | None = None
_tools_built_at = 0.0


def investigation_tools() -> InvestigationTools:
    """Built on the first request, not at start-up (the agent identity gets its roles after deployment), and rebuilt
    every CATALOG_REFRESH_SECONDS."""
    global _tools, _tools_built_at
    if _tools is None or time.monotonic() - _tools_built_at > CATALOG_REFRESH_SECONDS:
        _tools = build_investigation_tools()
        _tools_built_at = time.monotonic()
    return _tools


def build_investigation_tools() -> InvestigationTools:
    customer_id = os.environ["SENTINEL_WORKSPACE_CUSTOMER_ID"]
    catalog = load_catalog(os.environ["SENTINEL_WORKSPACE_ID"], get_token)
    return InvestigationTools(
        catalog,
        TierRouter(catalog),
        {Tier.ANALYTICS: AnalyticsTool(customer_id, get_token), Tier.LAKE: LakeHuntingTool(customer_id, get_token)},
    )


@tool(name="list_tables", description="List Sentinel tables whose name contains a text, with their tier and retention.")
async def list_tables(name_contains: str = "") -> str:
    tables = await asyncio.to_thread(lambda: investigation_tools().list_tables(name_contains))
    return json.dumps(tables)


@tool(
    name="run_query",
    description="Run a KQL query on one Sentinel table over the last lookback_hours. The tool picks the tier "
    "(Analytics first, data lake when needed) and returns the rows with the tier and the reason.",
)
async def run_query(table: str, kql: str, lookback_hours: float = 24, purpose: str = "") -> str:
    """table: the table the query reads; kql: the query; lookback_hours: the time range; purpose: why you need it."""
    # The tools use blocking HTTP calls: run them off the server's event loop.
    try:
        answer = await asyncio.to_thread(investigation_tools().run_query, table, kql, lookback_hours, purpose)
        return json.dumps(answer, default=str)
    except Exception as error:  # The model must see the failure to say so, instead of the run failing.
        logger.exception("run_query failed")
        return json.dumps({"error": f"{type(error).__name__}: {error}"[:1000]})


@tool(
    name="expand_to_lake",
    description="Search every lake-only table (network, DNS, authentication, syslog, ...) for one host, ip, user or "
    "domain over the last lookback_hours: hits per table, then the latest rows of the tables with hits.",
)
async def expand_to_lake(entity_type: str, value: str, lookback_hours: float = 24, reason: str = "") -> str:
    """entity_type: host, ip, user or domain; value: the name or address; reason: why the Analytics evidence isn't
    enough."""
    try:
        answer = await asyncio.to_thread(
            investigation_tools().expand_to_lake, entity_type, value, lookback_hours, reason
        )
        return json.dumps(answer, default=str)
    except Exception as error:  # The model must see the failure to say so, instead of the run failing.
        logger.exception("expand_to_lake failed")
        return json.dumps({"error": f"{type(error).__name__}: {error}"[:1000]})


# One run made 87 tool calls and hit the model's token rate limit (experiment 04, GOTCHAS G28): bound every run.
# When a limit is reached, the framework stops calling tools and asks the model to answer with what it has.
RUN_LIMITS = FunctionInvocationConfiguration(max_function_calls=30, max_duration_seconds=300)
# The OpenAI SDK retries 429s twice by default, honouring Retry-After; a 50k tokens-per-minute deployment needs more.
MODEL_MAX_RETRIES = 6


def create_agent() -> Agent:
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
        tools=[list_tables, run_query, expand_to_lake],
    )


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
    enable_instrumentation(enable_sensitive_data=False)
    # Telemetry is configured above: the hosting server must not configure a second exporter.
    server = ResponsesHostServer(create_agent, configure_observability=None)
    server.run()


if __name__ == "__main__":
    main()
