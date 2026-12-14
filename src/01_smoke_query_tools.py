"""Runs one query through each tool (Analytics: Log Analytics query API; lake: Graph runHuntingQuery) as the signed-in
user, and prints the router's decision, rows, bytes and latency. A smoke test before the agent identity uses them.

Settings: `azd env get-values > .env` (SENTINEL_WORKSPACE_ID, SENTINEL_WORKSPACE_CUSTOMER_ID). Optional: QUERY_TABLE,
QUERY_KQL, QUERY_DAYS (defaults: the lake probe table over the last day), and QUERY_IDENTITY=hunting-test to act as the
test app (app-only, infra/hunting-test-app.tf) instead of the signed-in user.
"""

import os
from datetime import UTC, datetime, timedelta
from urllib.error import HTTPError

from dotenv import load_dotenv

from benchmark.test_identity import make_credential
from sentinel_agent.query import QueryRequest
from sentinel_agent.query_tools import AnalyticsTool, LakeHuntingTool
from sentinel_agent.table_catalog import load_catalog
from sentinel_agent.tier_router import TierRouter


def build_request() -> QueryRequest:
    table = os.environ.get("QUERY_TABLE", "LakeProbe_CL")
    kql = os.environ.get("QUERY_KQL", f"{table} | take 10")
    days = float(os.environ.get("QUERY_DAYS", "1"))
    end = datetime.now(UTC)
    return QueryRequest(table=table, kql=kql, start=end - timedelta(days=days), end=end)


def run_and_report(tool, request: QueryRequest) -> None:
    try:
        result = tool.run(request)
    except HTTPError as error:
        print(f"{tool.source}: HTTP {error.code} {error.read()[:300]!r}")
        return
    print(f"{tool.source}: {result.row_count} rows, {result.bytes_returned} bytes, {result.latency_ms:.0f} ms")
    for row in result.rows[:3]:
        print(f"  {row}")


def main() -> None:
    load_dotenv()
    credential = make_credential()
    print(f"identity: {os.environ.get('QUERY_IDENTITY', 'signed-in user')}")

    def get_token(scope: str) -> str:
        return credential.get_token(scope).token

    customer_id = os.environ["SENTINEL_WORKSPACE_CUSTOMER_ID"]
    catalog = load_catalog(os.environ["SENTINEL_WORKSPACE_ID"], get_token)
    request = build_request()
    for part in TierRouter(catalog).plan(request):
        print(
            f"router: {part.decision.tier.value} ({part.decision.reason.value}) {part.request.start:%Y-%m-%d} to {part.request.end:%Y-%m-%d}"
        )
    run_and_report(AnalyticsTool(customer_id, get_token), request)
    run_and_report(LakeHuntingTool(customer_id, get_token), request)


if __name__ == "__main__":
    main()
