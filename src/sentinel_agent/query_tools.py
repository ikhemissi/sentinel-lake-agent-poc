"""The two query tools behind one interface (ADR-0001): the Analytics tier through the Log Analytics query API, and the
data lake through Microsoft Graph advanced hunting (`runHuntingQuery`). Both act as the caller's identity (the agent
identity at run time) and return a QueryResult."""

from sentinel_agent.http_client import JsonResponse, TokenProvider, post_json
from sentinel_agent.query import QueryRequest, QueryResult, Tier

LOG_ANALYTICS_SCOPE = "https://api.loganalytics.io/.default"
GRAPH_SCOPE = "https://graph.microsoft.com/.default"
GRAPH_HUNTING_URL = "https://graph.microsoft.com/v1.0/security/runHuntingQuery"


def iso_interval(request: QueryRequest) -> str:
    return f"{request.start:%Y-%m-%dT%H:%M:%SZ}/{request.end:%Y-%m-%dT%H:%M:%SZ}"


class AnalyticsTool:
    source = "log-analytics-query-api"

    def __init__(self, workspace_customer_id: str, get_token: TokenProvider):
        self._url = f"https://api.loganalytics.azure.com/v1/workspaces/{workspace_customer_id}/query"
        self._get_token = get_token

    def run(self, request: QueryRequest) -> QueryResult:
        payload = {"query": request.kql, "timespan": iso_interval(request)}
        response = post_json(self._url, payload, self._get_token(LOG_ANALYTICS_SCOPE))
        return parse_log_analytics_response(response)


class LakeHuntingTool:
    source = "graph-run-hunting-query"

    def __init__(self, workspace_customer_id: str, get_token: TokenProvider):
        self._workspace_customer_id = workspace_customer_id
        self._get_token = get_token

    def run(self, request: QueryRequest) -> QueryResult:
        # Without Timespan, advanced hunting looks back only 30 days, which would hide older lake data.
        payload = {
            "Query": request.kql,
            "Timespan": iso_interval(request),
            "workspaceId": self._workspace_customer_id,
        }
        response = post_json(GRAPH_HUNTING_URL, payload, self._get_token(GRAPH_SCOPE))
        return parse_hunting_response(response)


def parse_log_analytics_response(response: JsonResponse) -> QueryResult:
    tables = response.body.get("tables", [])
    first_table = tables[0] if tables else {"columns": [], "rows": []}
    return QueryResult(
        tier=Tier.ANALYTICS,
        source=AnalyticsTool.source,
        columns=[column["name"] for column in first_table["columns"]],
        rows=first_table["rows"],
        bytes_returned=response.bytes_returned,
        latency_ms=response.latency_ms,
    )


def parse_hunting_response(response: JsonResponse) -> QueryResult:
    columns = [column["name"] for column in response.body.get("schema", [])]
    # Graph returns each row as an object keyed by column name; keep the schema's column order.
    rows = [[row.get(column) for column in columns] for row in response.body.get("results", [])]
    return QueryResult(
        tier=Tier.LAKE,
        source=LakeHuntingTool.source,
        columns=columns,
        rows=rows,
        bytes_returned=response.bytes_returned,
        latency_ms=response.latency_ms,
    )
