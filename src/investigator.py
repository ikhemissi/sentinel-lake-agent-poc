"""The Sentinel investigation agent as a Foundry hosted agent: the thin adapter between Microsoft Agent Framework and the
framework-free tools of sentinel_agent (ADR-0004). Every call uses the agent's own identity (ADR-0002): the model in
Foundry, the Analytics tier through the Log Analytics query API, the lake through Graph advanced hunting (ADR-0001)."""

import asyncio
import json
import logging
import os
from functools import cache

from agent_framework import Agent, tool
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
- When the Analytics tables don't explain what happened (where a process connected to, what a script contained),
  use list_tables to find data lake tables (network sessions, archives) and query them for the same host and time.
- Use list_tables to find tables; use run_query to query them in KQL. You choose the table and the query; the tool
  decides whether it runs on the Analytics tier or the data lake, and tells you which, and why.
- Keep queries small: project the columns you need, use take or summarize.
- In your answer, say for each piece of evidence which tier it came from. Quote scripts and command lines exactly.
- If a query fails or returns nothing, say so; never invent evidence."""
# Columns that carry the detail an investigation needs: an Analytics answer without them escalates to the lake.
DETAIL_COLUMNS = {"ScenarioProcessEvents_CL": ["ProcessCommandLine"]}
logger = logging.getLogger("sentinel_investigator")


@cache
def credential() -> DefaultAzureCredential:
    return DefaultAzureCredential()


def get_token(scope: str) -> str:
    return credential().get_token(scope).token


@cache
def investigation_tools() -> InvestigationTools:
    """Built on the first request: the agent identity gets its workspace roles after deployment (postdeploy hook)."""
    customer_id = os.environ["SENTINEL_WORKSPACE_CUSTOMER_ID"]
    catalog = load_catalog(os.environ["SENTINEL_WORKSPACE_ID"], get_token)
    return InvestigationTools(
        catalog,
        TierRouter(catalog, DETAIL_COLUMNS),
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


def create_agent() -> Agent:
    model = FoundryChatClient(
        project_endpoint=os.environ["FOUNDRY_PROJECT_ENDPOINT"],
        model=os.environ["FOUNDRY_MODEL"],
        credential=credential(),
    )
    return Agent(
        client=model,
        name="sentinel-investigator",
        instructions=INSTRUCTIONS,
        tools=[list_tables, run_query],
    )


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    # Application Insights accepts only Entra-authenticated telemetry: the agent identity has the publisher role.
    configure_azure_monitor(
        connection_string=os.environ["APPLICATIONINSIGHTS_CONNECTION_STRING"], credential=credential()
    )
    enable_instrumentation(enable_sensitive_data=False)
    server = ResponsesHostServer(create_agent, configure_observability=None)
    server.run()


if __name__ == "__main__":
    main()
