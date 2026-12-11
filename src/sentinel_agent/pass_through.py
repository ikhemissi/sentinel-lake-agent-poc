"""The headers in which an MCP client passes its own tokens to the Sentinel MCP server (ADR-0005), one per audience."""

from sentinel_agent.query_tools import GRAPH_SCOPE, LOG_ANALYTICS_SCOPE
from sentinel_agent.table_catalog import ARM_SCOPE

# Lower case: HTTP header names are case-insensitive, and Starlette reads them in lower case.
TOKEN_HEADERS = {
    ARM_SCOPE: "x-sentinel-arm-token",
    LOG_ANALYTICS_SCOPE: "x-sentinel-loganalytics-token",
    GRAPH_SCOPE: "x-sentinel-graph-token",
}
