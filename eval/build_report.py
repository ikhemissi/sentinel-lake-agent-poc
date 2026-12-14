"""Builds the benchmark report from a runs file (eval/run_benchmark.py) and the runs' telemetry: per run, model calls,
tokens, queries per tier, latency and estimated cost at public list prices (eval/pricing.json); per question, min,
median and max. Writes eval/results/metrics-<stamp>.csv and eval/results/REPORT-<stamp>.md.

Usage, about 5 minutes after the runs (telemetry):
    PYTHONPATH=services/mcp-server:eval uv run python eval/build_report.py <stamp>
Settings: `azd env get-values > .env` (APPLICATION_INSIGHTS_ID); LAKE_DATA_GB (all lake data, for the cost bound).
"""

import csv
import json
import os
import sys
from pathlib import Path

from azure.identity import AzureCliCredential
from dotenv import load_dotenv

from benchmark.costs import lake_cost_upper_bound, load_pricing, model_cost, spread
from benchmark.telemetry import run_metrics, telemetry_workspace_id

EVAL_DIR = Path(__file__).resolve().parent
RESULTS_DIR = EVAL_DIR / "results"
METRIC_COLUMNS = [
    "question_id",
    "run",
    "trace_id",
    "status",
    "seconds",
    "model_calls",
    "input_tokens",
    "cached_input_tokens",
    "output_tokens",
    "model_seconds",
    "analytics_queries",
    "analytics_seconds",
    "lake_queries",
    "lake_seconds",
    "rows",
    "bytes_returned",
    "model_cost_usd",
    "lake_cost_bound_usd",
]
SUMMARY_FIELDS = [
    ("seconds", "End to end (s)", "{:.0f}"),
    ("model_calls", "Model calls", "{:.0f}"),
    ("input_tokens", "Input tokens", "{:,.0f}"),
    ("output_tokens", "Output tokens", "{:,.0f}"),
    ("analytics_queries", "Analytics queries", "{:.0f}"),
    ("lake_queries", "Lake queries", "{:.0f}"),
    ("lake_seconds", "Lake query time (s)", "{:.1f}"),
    ("model_cost_usd", "Model cost (USD)", "{:.4f}"),
]


def measured_runs(stamp: str, pricing, lake_data_gb: float) -> list[dict]:
    with (RESULTS_DIR / f"runs-{stamp}.csv").open() as runs_file:
        runs = list(csv.DictReader(runs_file))
    credential = AzureCliCredential()

    def get_token(scope: str) -> str:
        return credential.get_token(scope).token

    workspace = telemetry_workspace_id(os.environ["APPLICATION_INSIGHTS_ID"], get_token)
    metrics = run_metrics(workspace, [run["trace_id"] for run in runs], get_token)
    measured = []
    for run in runs:
        found = metrics.get(run["trace_id"], {})
        row = {column: run.get(column) or found.get(column, 0) for column in METRIC_COLUMNS}
        row["model_cost_usd"] = model_cost(
            pricing, int(row["input_tokens"]), int(row["cached_input_tokens"]), int(row["output_tokens"])
        )
        row["lake_cost_bound_usd"] = lake_cost_upper_bound(pricing, int(row["lake_queries"]), lake_data_gb)
        measured.append(row)
    return measured


def summary_table(rows: list[dict], questions: list[dict]) -> list[str]:
    lines = ["| Question | Kind | Runs | " + " | ".join(label for _, label, _ in SUMMARY_FIELDS) + " |"]
    lines.append("|---" * (3 + len(SUMMARY_FIELDS)) + "|")
    for question in questions:
        runs = [row for row in rows if row["question_id"] == question["id"] and row["status"] == "completed"]
        if not runs:
            continue
        cells = []
        for field, _, number_format in SUMMARY_FIELDS:
            low, middle, high = spread([float(run[field]) for run in runs])
            cells.append(f"{number_format.format(middle)} ({number_format.format(low)}–{number_format.format(high)})")
        lines.append(f"| {question['id']} | {question['kind']} | {len(runs)} | " + " | ".join(cells) + " |")
    return lines


def write_report(stamp: str, rows: list[dict], questions: list[dict], pricing_source: str, lake_data_gb: float) -> None:
    failed = [row for row in rows if row["status"] != "completed"]
    lake_cost_bound = sum(float(row["lake_cost_bound_usd"]) for row in rows)
    lake_line = (
        f"Lake query cost: at most ${lake_cost_bound:.6f} for all runs together (bound: every lake query counted as "
        f"scanning all {lake_data_gb * 1024:.1f} MB of lake data; the data analyzed per query isn't reported, GOTCHAS "
        "G11). Analytics queries have no per-query charge."
    )
    lines = [
        f"# Benchmark {stamp}",
        "",
        "Median (min–max) per question. Model cost at public list prices, no discount; source: " + pricing_source,
        "",
        *summary_table(rows, questions),
        "",
        lake_line,
        "",
        f"Failed runs: {len(failed)}"
        + (" (" + ", ".join(f"{row['question_id']} run {row['run']}" for row in failed) + ")" if failed else ""),
        "",
        f"Per-run figures: [metrics-{stamp}.csv](metrics-{stamp}.csv); answers: [answers-{stamp}.jsonl](answers-{stamp}.jsonl).",
    ]
    (RESULTS_DIR / f"REPORT-{stamp}.md").write_text("\n".join(lines) + "\n")


def main() -> None:
    load_dotenv()
    stamp = sys.argv[1]
    pricing_file = EVAL_DIR / "pricing.json"
    pricing = load_pricing(pricing_file)
    lake_data_gb = float(os.environ.get("LAKE_DATA_GB", "0.001"))
    questions = json.loads((EVAL_DIR / "questions.json").read_text())
    rows = measured_runs(stamp, pricing, lake_data_gb)
    with (RESULTS_DIR / f"metrics-{stamp}.csv").open("w", newline="") as metrics_file:
        writer = csv.DictWriter(metrics_file, fieldnames=METRIC_COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
    write_report(stamp, rows, questions, json.loads(pricing_file.read_text())["source"], lake_data_gb)
    missing = [row["trace_id"] for row in rows if not int(row["model_calls"] or 0)]
    print(f"Report: eval/results/REPORT-{stamp}.md ({len(rows)} runs, {len(missing)} without telemetry yet)")


if __name__ == "__main__":
    main()
