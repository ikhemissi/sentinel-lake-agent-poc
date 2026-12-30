"""Runs the benchmark questions (eval/questions.json) against the deployed agent, RUNS_PER_QUESTION times each, one
after the other, as the signed-in user. Each run gets its own W3C trace id, so its telemetry can be found afterwards
(eval/build_report.py). Writes eval/results/runs-<stamp>.csv and the answers to answers-<stamp>.jsonl.
Each run is sent as a stored background response and polled (RESPONSE_MODE=foreground for the former single request).
Settings: `azd env get-values > .env` (FOUNDRY_PROJECT_ENDPOINT); optional RUNS_PER_QUESTION (default 3), QUESTION_IDS.
"""

import csv
import json
import os
import secrets
import time
import urllib.request
from datetime import UTC, datetime
from pathlib import Path
from urllib.error import HTTPError

from azure.core.credentials import AccessToken
from azure.identity import AzureCliCredential
from dotenv import load_dotenv

EVAL_DIR = Path(__file__).resolve().parent
AGENT_SCOPE = "https://ai.azure.com/.default"
RUN_TIMEOUT_SECONDS = 900
POLL_INTERVAL_SECONDS = 5
UNFINISHED_STATUSES = ("queued", "in_progress")
CSV_COLUMNS = [
    "question_id",
    "run",
    "trace_id",
    "started_utc",
    "status",
    "seconds",
    "endpoint_input_tokens",
    "endpoint_cached_input_tokens",
    "endpoint_output_tokens",
    "answer_characters",
]


def agent_url(response_id: str = "") -> str:
    project = os.environ["FOUNDRY_PROJECT_ENDPOINT"].rstrip("/")
    path = f"/{response_id}" if response_id else ""
    return f"{project}/agents/sentinel-investigator/endpoint/protocols/openai/responses{path}?api-version=v1"


# Polling asks for a token every few seconds; the Azure CLI took up to 26 s per token (2026-12-30) and azure-identity
# gives it 10 s by default: reuse a token until it nears expiry, and give the CLI more time.
TOKEN_REFRESH_MARGIN_SECONDS = 300
CLI_TIMEOUT_SECONDS = 60
cached_tokens: dict[int, AccessToken] = {}


def agent_token(credential: AzureCliCredential) -> str:
    token = cached_tokens.get(id(credential))
    if token is None or token.expires_on - time.time() < TOKEN_REFRESH_MARGIN_SECONDS:
        token = credential.get_token(AGENT_SCOPE)
        cached_tokens[id(credential)] = token
    return token.token


def new_credential() -> AzureCliCredential:
    return AzureCliCredential(process_timeout=CLI_TIMEOUT_SECONDS)


def call_agent(
    method: str,
    url: str,
    credential: AzureCliCredential,
    body: dict | None = None,
    headers: dict[str, str] | None = None,
) -> dict:
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(url, data=data, method=method)
    request.add_header("Authorization", f"Bearer {agent_token(credential)}")
    request.add_header("Content-Type", "application/json")
    for name, value in (headers or {}).items():
        request.add_header(name, value)
    with urllib.request.urlopen(request, timeout=RUN_TIMEOUT_SECONDS) as response:
        return json.loads(response.read())


def wait_for_completion(body: dict, fetch, sleep=time.sleep, deadline_seconds: float = RUN_TIMEOUT_SECONDS) -> dict:
    """Polls a background response until it ends. `fetch(response_id)` returns its current state."""
    waited = 0.0
    while body.get("status") in UNFINISHED_STATUSES:
        if waited >= deadline_seconds:
            return {**body, "status": "timeout", "error": f"still {body.get('status')} after {waited:.0f} s"}
        sleep(POLL_INTERVAL_SECONDS)
        waited += POLL_INTERVAL_SECONDS
        body = fetch(body["id"])
    return body


def run_seconds(body: dict, client_seconds: float) -> float:
    """The service's own start and end times when it reports both, so the poll interval doesn't round the duration."""
    created, completed = body.get("created_at"), body.get("completed_at")
    if created and completed:
        return float(completed - created)
    return client_seconds


def ask(question: str, credential: AzureCliCredential) -> tuple[str, dict, float, str]:
    """One run: (trace id, response body or error, seconds, status). Background mode by default: a foreground request
    ends after about 300 s (GOTCHAS G43, experiment 12); RESPONSE_MODE=foreground compares with earlier rounds."""
    trace_id = secrets.token_hex(16)
    is_background = os.environ.get("RESPONSE_MODE", "background") == "background"
    request_body = {"input": question} | ({"background": True, "store": True} if is_background else {})
    headers = {"traceparent": f"00-{trace_id}-{secrets.token_hex(8)}-01"}
    started = time.perf_counter()
    try:
        body = call_agent("POST", agent_url(), credential, request_body, headers)
        body = wait_for_completion(body, lambda response_id: call_agent("GET", agent_url(response_id), credential))
    except (HTTPError, TimeoutError) as error:
        return trace_id, {"error": str(error)}, time.perf_counter() - started, "failed"
    return trace_id, body, run_seconds(body, time.perf_counter() - started), body.get("status", "unknown")


def answer_text(body: dict) -> str:
    parts = []
    for item in body.get("output", []):
        for content in item.get("content", []) or []:
            if content.get("type") == "output_text":
                parts.append(content.get("text", ""))
    return "\n".join(parts)


def run_row(
    question_id: str, run: int, trace_id: str, started: datetime, status: str, seconds: float, body: dict
) -> dict:
    usage = body.get("usage") or {}
    return {
        "question_id": question_id,
        "run": run,
        "trace_id": trace_id,
        "started_utc": f"{started:%Y-%m-%dT%H:%M:%SZ}",
        "status": status,
        "seconds": round(seconds, 1),
        "endpoint_input_tokens": usage.get("input_tokens", 0),
        "endpoint_cached_input_tokens": (usage.get("input_tokens_details") or {}).get("cached_tokens", 0),
        "endpoint_output_tokens": usage.get("output_tokens", 0),
        "answer_characters": len(answer_text(body)),
    }


def main() -> None:
    load_dotenv()
    questions = json.loads((EVAL_DIR / "questions.json").read_text())
    selected = os.environ.get("QUESTION_IDS")
    if selected:
        questions = [question for question in questions if question["id"] in selected.split(",")]
    runs_per_question = int(os.environ.get("RUNS_PER_QUESTION", "3"))
    stamp = f"{datetime.now(UTC):%Y%m%dT%H%MZ}"
    results_dir = EVAL_DIR / "results"
    credential = new_credential()

    with (
        (results_dir / f"runs-{stamp}.csv").open("w", newline="") as runs_file,
        (results_dir / f"answers-{stamp}.jsonl").open("w") as answers_file,
    ):
        writer = csv.DictWriter(runs_file, fieldnames=CSV_COLUMNS)
        writer.writeheader()
        for question in questions:
            for run in range(1, runs_per_question + 1):
                started = datetime.now(UTC)
                trace_id, body, seconds, status = ask(question["text"], credential)
                row = run_row(question["id"], run, trace_id, started, status, seconds, body)
                writer.writerow(row)
                runs_file.flush()
                answers_file.write(json.dumps({**row, "answer": answer_text(body) or body.get("error", "")}) + "\n")
                answers_file.flush()
                print(f"{question['id']} run {run}: {status} in {seconds:.0f} s (trace {trace_id})", flush=True)
    print(f"Done: eval/results/runs-{stamp}.csv")


if __name__ == "__main__":
    main()
