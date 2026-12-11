"""Reads one benchmark run's measurements from Application Insights (its Log Analytics workspace), by trace id: model
calls and tokens, and the agent's queries per tier with rows, bytes and latency (spans `sentinel.query`)."""

from sentinel_agent.http_client import TokenProvider, get_json, post_json

ARM_SCOPE = "https://management.azure.com/.default"
LOG_ANALYTICS_SCOPE = "https://api.loganalytics.io/.default"

RUN_METRICS_QUERY = """
let traces = dynamic({trace_ids});
let model = AppDependencies
    | where OperationId in (traces) and Name startswith "chat"
    | summarize model_calls = count(),
        input_tokens = sum(toint(Properties["gen_ai.usage.input_tokens"])),
        cached_input_tokens = sum(toint(Properties["gen_ai.usage.cache_read.input_tokens"])),
        output_tokens = sum(toint(Properties["gen_ai.usage.output_tokens"])),
        model_seconds = sum(DurationMs) / 1000.0
      by OperationId;
let tool_queries = AppDependencies
    | where OperationId in (traces) and Name == "sentinel.query"
    | extend tier = tostring(Properties["route.tier"])
    | summarize analytics_queries = countif(tier == "analytics"), lake_queries = countif(tier == "lake"),
        analytics_seconds = sumif(todouble(Properties["query.latency_ms"]), tier == "analytics") / 1000.0,
        lake_seconds = sumif(todouble(Properties["query.latency_ms"]), tier == "lake") / 1000.0,
        rows = sum(toint(Properties["query.rows"])), bytes_returned = sum(tolong(Properties["query.bytes"]))
      by OperationId;
model | join kind=leftouter tool_queries on OperationId | project-away OperationId1
"""


def telemetry_workspace_id(application_insights_id: str, get_token: TokenProvider) -> str:
    """The workspace (customer) id behind a workspace-based Application Insights resource."""
    arm_token = get_token(ARM_SCOPE)
    component = get_json(f"https://management.azure.com{application_insights_id}?api-version=2020-02-02", arm_token)
    workspace_id = component.body["properties"]["WorkspaceResourceId"]
    workspace = get_json(f"https://management.azure.com{workspace_id}?api-version=2025-07-01", arm_token)
    return workspace.body["properties"]["customerId"]


def run_metrics(workspace_customer_id: str, trace_ids: list[str], get_token: TokenProvider) -> dict[str, dict]:
    """Measurements per trace id; traces without telemetry yet are missing from the result."""
    quoted = ", ".join(f'"{trace_id}"' for trace_id in trace_ids)
    url = f"https://api.loganalytics.azure.com/v1/workspaces/{workspace_customer_id}/query"
    payload = {"query": RUN_METRICS_QUERY.replace("{trace_ids}", f"[{quoted}]"), "timespan": "P7D"}
    table = post_json(url, payload, get_token(LOG_ANALYTICS_SCOPE)).body["tables"][0]
    columns = [column["name"] for column in table["columns"]]
    rows = [dict(zip(columns, row, strict=True)) for row in table["rows"]]
    return {row["OperationId"]: {key: value or 0 for key, value in row.items()} for row in rows}
