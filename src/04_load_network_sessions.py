"""Loads firewall and network sessions into the lake-only table ScenarioNetworkSessions_CL for the latest XYZ001
scenario already loaded (src/02_load_scenario.py): the incident's connections, timed from its PowerShell event, and
24 hours of ordinary traffic. The rows are queryable in the lake 90 to 120 minutes after the first load of the table.
Settings: `azd env get-values > .env` (SCENARIO_NETWORK_*, SENTINEL_WORKSPACE_CUSTOMER_ID)."""

import os
from datetime import UTC, datetime, timedelta

from azure.identity import AzureCliCredential
from dotenv import load_dotenv

from datagen.logs_ingestion import send_rows
from datagen.network_sessions import background_sessions, incident_sessions
from sentinel_agent.query import QueryRequest
from sentinel_agent.query_tools import AnalyticsTool

LATEST_SCENARIO_QUERY = """ScenarioProcessEvents_CL
| where FileName =~ "powershell.exe"
| summarize arg_max(TimeGenerated, ScenarioId)"""
BACKGROUND_HOURS = 24
BACKGROUND_ROWS_PER_HOUR = 20


def latest_scenario(customer_id: str) -> tuple[str, datetime]:
    credential = AzureCliCredential()
    tool = AnalyticsTool(customer_id, lambda scope: credential.get_token(scope).token)
    end = datetime.now(UTC)
    request = QueryRequest("ScenarioProcessEvents_CL", LATEST_SCENARIO_QUERY, start=end - timedelta(days=30), end=end)
    result = tool.run(request)
    if result.row_count == 0:
        raise SystemExit("No scenario loaded yet: run src/02_load_scenario.py first.")
    started = datetime.fromisoformat(result.column_values("TimeGenerated")[0])
    return result.column_values("ScenarioId")[0], started


def main() -> None:
    load_dotenv()
    scenario_id, powershell_started = latest_scenario(os.environ["SENTINEL_WORKSPACE_CUSTOMER_ID"])
    now = datetime.now(UTC)
    incident_rows = incident_sessions(scenario_id, powershell_started, now)
    rows = incident_rows + background_sessions(scenario_id, now, BACKGROUND_HOURS, BACKGROUND_ROWS_PER_HOUR, seed=42)
    send_rows(
        os.environ["SCENARIO_NETWORK_INGESTION_ENDPOINT"],
        os.environ["SCENARIO_NETWORK_DCR_IMMUTABLE_ID"],
        os.environ["SCENARIO_NETWORK_STREAM_NAME"],
        rows,
    )
    print(
        f"Loaded {len(rows)} network sessions for {scenario_id} ({len(incident_rows)} from the incident) at {now:%H:%M} UTC"
    )


if __name__ == "__main__":
    main()
