"""The Sentinel investigation tools as an MCP server (ADR-0005): list_tables, run_query (tier router) and expand_to_lake,
built on sentinel_agent. Hosted on Azure Functions as a self-hosted MCP server (stateless streamable HTTP at /mcp).

Pass-through identity: the server holds no Sentinel permission. Each call carries the caller's own tokens in headers
(Azure Resource Manager, Log Analytics, Microsoft Graph); they are used for that call only and never logged or stored.
"""

import asyncio
import json
import logging
import os
import time
from collections.abc import Callable

import uvicorn
from mcp.server.mcpserver import Context, MCPServer
from mcp.server.transport_security import TransportSecuritySettings
from starlette.applications import Starlette
from starlette.requests import Request

from sentinel_agent.http_client import TokenProvider
from sentinel_agent.investigation import InvestigationTools
from sentinel_agent.pass_through import TOKEN_HEADERS
from sentinel_agent.query import Tier
from sentinel_agent.query_tools import AnalyticsTool, LakeHuntingTool
from sentinel_agent.table_catalog import TableInfo, load_catalog
from sentinel_agent.tier_router import TierRouter

# The table catalogue (names, plans, retentions, columns) is shared by all callers and reloaded after this delay.
CATALOG_REFRESH_SECONDS = 600
logger = logging.getLogger("sentinel_mcp_server")


def allowed_hosts() -> list[str]:
    """Behind the Functions host the Host header is the app's own name; the SDK's default accepts only localhost."""
    hosts = ["127.0.0.1:*", "localhost:*"]
    if os.environ.get("WEBSITE_HOSTNAME"):
        hosts.append(os.environ["WEBSITE_HOSTNAME"])
    return hosts


# The SDK continues the caller's trace from the MCP request's _meta (traceparent) and opens a span per tool call, so the
# query spans of a call count in the caller's run (ADR-0005 E6).
mcp = MCPServer("sentinel-investigation")


def http_app() -> Starlette:
    """Stateless streamable HTTP at /mcp, as Functions hosts self-hosted MCP servers. A new app per call: the SDK's
    session manager starts only once per app."""
    return mcp.streamable_http_app(
        stateless_http=True,
        transport_security=TransportSecuritySettings(
            enable_dns_rebinding_protection=True, allowed_hosts=allowed_hosts()
        ),
    )


_catalog: dict[str, TableInfo] | None = None
_catalog_loaded_at = 0.0


def caller_tokens(request: Request) -> TokenProvider:
    def get_token(scope: str) -> str:
        token = request.headers.get(TOKEN_HEADERS[scope], "")
        if not token:
            raise PermissionError(f"Missing header {TOKEN_HEADERS[scope]}: the caller must pass its own token.")
        return token

    return get_token


def catalog(get_token: TokenProvider) -> dict[str, TableInfo]:
    global _catalog, _catalog_loaded_at
    if _catalog is None or time.monotonic() - _catalog_loaded_at > CATALOG_REFRESH_SECONDS:
        _catalog = load_catalog(os.environ["SENTINEL_WORKSPACE_ID"], get_token)
        _catalog_loaded_at = time.monotonic()
    return _catalog


def tools_for(request: Request) -> InvestigationTools:
    get_token = caller_tokens(request)
    tables = catalog(get_token)
    customer_id = os.environ["SENTINEL_WORKSPACE_CUSTOMER_ID"]
    return InvestigationTools(
        tables,
        TierRouter(tables),
        {Tier.ANALYTICS: AnalyticsTool(customer_id, get_token), Tier.LAKE: LakeHuntingTool(customer_id, get_token)},
    )


async def run_tool(ctx: Context, tool_name: str, call: Callable[[InvestigationTools], object]) -> str:
    """Runs one investigation tool with the caller's tokens, off the event loop (the tools use blocking HTTP calls).
    Failures go back to the model as text."""
    request = ctx.request_context.request

    def run_with_caller_identity() -> object:
        return call(tools_for(request))

    try:
        answer = await asyncio.to_thread(run_with_caller_identity)
        return json.dumps(answer, default=str)
    except Exception as error:  # The model must see the failure to say so, instead of the call failing.
        logger.exception("%s failed", tool_name)
        return json.dumps({"error": f"{type(error).__name__}: {error}"[:1000]})


@mcp.tool()
async def list_tables(ctx: Context, name_contains: str = "") -> str:
    """List Sentinel tables whose name contains a text, with their tier and retention."""
    return await run_tool(ctx, "list_tables", lambda tools: tools.list_tables(name_contains))


@mcp.tool()
async def run_query(ctx: Context, table: str, kql: str, lookback_hours: float = 24, purpose: str = "") -> str:
    """Run a KQL query on one Sentinel table over the last lookback_hours. The server picks the tier (Analytics first,
    data lake for lake-only tables and for the part older than the Analytics retention) and returns the rows with the
    tier and the reason. table: the table the query reads; kql: the query; purpose: why you need it."""
    return await run_tool(ctx, "run_query", lambda tools: tools.run_query(table, kql, lookback_hours, purpose))


@mcp.tool()
async def expand_to_lake(
    ctx: Context, entity_type: str, value: str, lookback_hours: float = 24, reason: str = ""
) -> str:
    """Search every lake-only table (network, DNS, authentication, syslog, ...) for one host, ip, user or domain over
    the last lookback_hours: hits per table, then the latest rows of the tables with hits. entity_type: host, ip, user
    or domain; value: the name or address; reason: why the Analytics evidence isn't enough."""
    return await run_tool(
        ctx, "expand_to_lake", lambda tools: tools.expand_to_lake(entity_type, value, lookback_hours, reason)
    )


def configure_telemetry() -> None:
    connection_string = os.environ.get("APPLICATIONINSIGHTS_CONNECTION_STRING")
    if not connection_string:
        return
    from azure.identity import ManagedIdentityCredential
    from azure.monitor.opentelemetry import configure_azure_monitor

    # The server's own (user-assigned) identity only publishes telemetry to the Entra-only Application Insights;
    # every trace is kept (G26).
    configure_azure_monitor(
        connection_string=connection_string,
        credential=ManagedIdentityCredential(client_id=os.environ["AZURE_CLIENT_ID"]),
        sampling_ratio=1.0,
    )


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    # The Azure SDK logs every HTTP call at INFO, the telemetry exporter's own uploads included.
    logging.getLogger("azure").setLevel(logging.WARNING)
    configure_telemetry()
    uvicorn.run(http_app(), host="127.0.0.1", port=int(os.environ.get("FUNCTIONS_CUSTOMHANDLER_PORT", "8000")))
