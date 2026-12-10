"""The agent's investigation tools, free of any agent framework (ADR-0004): the model asks for a query, the tier router
decides where it runs (ADR-0003), the matching tool runs it (ADR-0001), and every call is traced with its tier, reason,
rows, bytes and latency (PRD O3, R4)."""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from opentelemetry import trace

from sentinel_agent.query import QueryRequest, QueryResult, RouteDecision, Tier
from sentinel_agent.table_catalog import TableInfo
from sentinel_agent.tier_router import TierRouter

MAX_ROWS_FOR_MODEL = 50
MAX_CELL_CHARACTERS = 4000
tracer = trace.get_tracer("sentinel_agent.investigation")


class InvestigationTools:
    def __init__(
        self,
        catalog: dict[str, TableInfo],
        router: TierRouter,
        tools_by_tier: dict[Tier, object],
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ):
        self._catalog = catalog
        self._router = router
        self._tools_by_tier = tools_by_tier
        self._now = now

    def list_tables(self, name_contains: str = "") -> list[dict]:
        """Tables whose name contains the text, with their tier and retentions."""
        matches = [table for name, table in sorted(self._catalog.items()) if name_contains.lower() in name.lower()]
        return [
            {
                "table": table.name,
                "tier": Tier.LAKE.value if table.is_lake_only else Tier.ANALYTICS.value,
                "analytics_retention_days": table.analytics_retention_days,
                "total_retention_days": table.total_retention_days,
            }
            for table in matches[:MAX_ROWS_FOR_MODEL]
        ]

    def run_query(self, table: str, kql: str, lookback_hours: float = 24, purpose: str = "") -> dict:
        end = self._now()
        request = QueryRequest(table, kql, start=end - timedelta(hours=lookback_hours), end=end, purpose=purpose)
        decision = self._router.route(request)
        result = self._run(request, decision)
        escalation = self._router.escalate(request, decision, result)
        if escalation is None:
            return describe(decision, result)
        lake_result = self._run(request, escalation)
        return describe(escalation, lake_result, escalated_from=decision)

    def _run(self, request: QueryRequest, decision: RouteDecision) -> QueryResult:
        tool = self._tools_by_tier[decision.tier]
        with tracer.start_as_current_span("sentinel.query") as span:
            span.set_attribute("route.tier", decision.tier.value)
            span.set_attribute("route.reason", decision.reason.value)
            span.set_attribute("query.table", request.table)
            span.set_attribute("query.purpose", request.purpose)
            result = tool.run(request)
            span.set_attribute("query.source", result.source)
            span.set_attribute("query.rows", result.row_count)
            span.set_attribute("query.bytes", result.bytes_returned)
            span.set_attribute("query.latency_ms", result.latency_ms)
            return result


def describe(decision: RouteDecision, result: QueryResult, escalated_from: RouteDecision | None = None) -> dict:
    """What the model sees: the evidence and where it came from, with rows and long cells cut to keep prompts small."""
    shown_rows = [[shorten(cell) for cell in row] for row in result.rows[:MAX_ROWS_FOR_MODEL]]
    description = {
        "tier": decision.tier.value,
        "route_reason": decision.reason.value,
        "source": result.source,
        "columns": result.columns,
        "rows": shown_rows,
        "row_count": result.row_count,
        "rows_truncated": result.row_count > MAX_ROWS_FOR_MODEL,
        "latency_ms": round(result.latency_ms),
    }
    if escalated_from is not None:
        description["escalated_from"] = escalated_from.tier.value
    return description


def shorten(cell: object) -> object:
    if isinstance(cell, str) and len(cell) > MAX_CELL_CHARACTERS:
        return cell[:MAX_CELL_CHARACTERS] + " …[truncated]"
    return cell
