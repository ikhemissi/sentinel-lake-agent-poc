"""Runs one day's fixed set of lake queries on LakeVolumeTraffic_CL (experiment 08), as the test app with the agent's
permissions, and appends what each returned to eval/results/lake-cost-queries.jsonl. The billing meter "Data lake
query Data Analyzed" is daily: run only one set per UTC day, with no other lake queries that day, and read the meter
the next day.

Settings: `azd env get-values > .env`; QUERY_SET = full-scan (day 1) or last-6h (day 2); QUERY_IDENTITY=hunting-test.
"""

import json
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path

from dotenv import load_dotenv

from benchmark.test_identity import make_credential
from sentinel_agent.query import QueryRequest
from sentinel_agent.query_tools import LakeHuntingTool

TABLE = "LakeVolumeTraffic_CL"
RUNS_PER_SET = 3
# Each set reads the same rows several times, so the meter divided by RUNS_PER_SET gives the GB analyzed per query.
QUERY_SETS = {
    "full-scan": (f"{TABLE} | count", timedelta(hours=72)),
    "last-6h": (f"{TABLE} | where TimeGenerated > ago(6h) | count", timedelta(hours=6)),
}
RESULTS_FILE = Path(__file__).resolve().parent.parent / "eval" / "results" / "lake-cost-queries.jsonl"


def main() -> None:
    load_dotenv()
    query_set = os.environ["QUERY_SET"]
    kql, time_range = QUERY_SETS[query_set]
    credential = make_credential()
    tool = LakeHuntingTool(
        os.environ["SENTINEL_WORKSPACE_CUSTOMER_ID"], lambda scope: credential.get_token(scope).token
    )
    for run in range(1, RUNS_PER_SET + 1):
        end = datetime.now(UTC)
        result = tool.run(
            QueryRequest(TABLE, kql, start=end - time_range, end=end, purpose=f"experiment 08 {query_set}")
        )
        record = {
            "utc": f"{end:%Y-%m-%dT%H:%M:%SZ}",
            "query_set": query_set,
            "run": run,
            "kql": kql,
            "time_range_hours": time_range.total_seconds() / 3600,
            "rows": result.rows,
            "latency_ms": round(result.latency_ms),
        }
        with RESULTS_FILE.open("a") as results:
            results.write(json.dumps(record) + "\n")
        print(f"{query_set} run {run}: {result.rows} in {result.latency_ms / 1000:.1f} s")


if __name__ == "__main__":
    main()
