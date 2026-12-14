"""Finds the latest XYZ001 scenario loaded by scripts/test-data/load_scenario.py: its id and the time of its encoded
PowerShell event, from which the other sources' rows are timed."""

from datetime import UTC, datetime, timedelta

from azure.identity import AzureCliCredential

from sentinel_tools.query import QueryRequest
from sentinel_tools.query_tools import AnalyticsTool

LATEST_SCENARIO_QUERY = """ScenarioProcessEvents_CL
| where FileName =~ "powershell.exe"
| summarize arg_max(TimeGenerated, ScenarioId)"""


def latest_scenario(workspace_customer_id: str) -> tuple[str, datetime]:
    credential = AzureCliCredential()
    tool = AnalyticsTool(workspace_customer_id, lambda scope: credential.get_token(scope).token)
    end = datetime.now(UTC)
    request = QueryRequest("ScenarioProcessEvents_CL", LATEST_SCENARIO_QUERY, start=end - timedelta(days=30), end=end)
    result = tool.run(request)
    if result.row_count == 0:
        raise SystemExit("No scenario loaded yet: run scripts/test-data/load_scenario.py first.")
    started = datetime.fromisoformat(result.column_values("TimeGenerated")[0])
    return result.column_values("ScenarioId")[0], started
