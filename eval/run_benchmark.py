"""Runs the benchmark questions (eval/questions.json) against the deployed agent, RUNS_PER_QUESTION times each, one
after the other, as the signed-in user. Each run gets its own W3C trace id, so its telemetry can be found afterwards
(eval/build_report.py). Writes eval/results/runs-<stamp>.csv and the answers to answers-<stamp>.jsonl.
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

from azure.identity import AzureCliCredential
from dotenv import load_dotenv

EVAL_DIR = Path(__file__).resolve().parent
AGENT_SCOPE = "https://ai.azure.com/.default"
RUN_TIMEOUT_SECONDS = 900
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


def agent_url() -> str:
    project = os.environ["FOUNDRY_PROJECT_ENDPOINT"].rstrip("/")
    return f"{project}/agents/sentinel-investigator/endpoint/protocols/openai/responses?api-version=v1"


def ask(question: str, credential: AzureCliCredential) -> tuple[str, dict, float, str]:
    """One run: (trace id, response body or error, seconds, status)."""
    trace_id = secrets.token_hex(16)
    request = urllib.request.Request(agent_url(), data=json.dumps({"input": question}).encode(), method="POST")
    request.add_header("Authorization", f"Bearer {credential.get_token(AGENT_SCOPE).token}")
    request.add_header("Content-Type", "application/json")
    request.add_header("traceparent", f"00-{trace_id}-{secrets.token_hex(8)}-01")
    started = time.perf_counter()
    try:
        with urllib.request.urlopen(request, timeout=RUN_TIMEOUT_SECONDS) as response:
            body = json.loads(response.read())
        status = body.get("status", "unknown")
    except (HTTPError, TimeoutError) as error:
        body, status = {"error": str(error)}, "failed"
    return trace_id, body, time.perf_counter() - started, status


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
    credential = AzureCliCredential()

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
