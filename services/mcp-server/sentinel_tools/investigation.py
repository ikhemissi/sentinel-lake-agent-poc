"""The agent's investigation tools, free of any agent framework (ADR-0004): the model asks for a query, the tier router
decides where it runs (ADR-0003), the matching tool runs it (ADR-0001); and when the Analytics evidence is not enough,
expand_to_lake searches the lake-only tables for an entity. Every call is traced with its tier, reason, rows, bytes and
latency (PRD O3, R4)."""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from opentelemetry import trace

from sentinel_tools.lake_expansion import (
    MAX_TABLES_WITH_DETAILS,
    EntityType,
    check_value,
    count_query,
    detail_query,
    matching_tables,
)
from sentinel_tools.query import QueryRequest, QueryResult, RouteDecision, RouteReason, Tier
from sentinel_tools.table_catalog import TableInfo
from sentinel_tools.tier_router import RoutedPart, TierRouter

MAX_ROWS_FOR_MODEL = 50
MAX_CELL_CHARACTERS = 4000
MAX_DESCRIPTION_CHARACTERS = 200
tracer = trace.get_tracer("sentinel_tools.investigation")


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
        return [table_summary(table) for table in matches[:MAX_ROWS_FOR_MODEL]]

    def run_query(self, table: str, kql: str, lookback_hours: float = 24, purpose: str = "") -> dict:
        end = self._now()
        request = QueryRequest(table, kql, start=end - timedelta(hours=lookback_hours), end=end, purpose=purpose)
        parts = self._router.plan(request)
        results = [self._run(part.request, part.decision) for part in parts]
        if len(parts) == 1:
            answer = describe(parts[0].decision, results[0])
        else:
            answer = describe_split(parts, results)
        return answer | table_notes(self._catalog.get(table), answer["columns"])

    def expand_to_lake(self, entity_type: str, value: str, lookback_hours: float = 24, reason: str = "") -> dict:
        """Counts the entity's rows in every lake-only table that can mention it, then returns the latest rows of the
        tables with hits (at most MAX_TABLES_WITH_DETAILS)."""
        entity = EntityType(entity_type)
        safe_value = check_value(value)
        matches = matching_tables(self._catalog, entity)
        if not matches:
            return {"checked_tables": [], "hits": {}, "evidence": {}}
        end = self._now()
        start = end - timedelta(hours=lookback_hours)

        def lake_request(table: str, kql: str) -> tuple[QueryRequest, RouteDecision]:
            request = QueryRequest(table, kql, start=start, end=end, purpose=f"expand_to_lake {entity}: {reason}")
            return request, RouteDecision(Tier.LAKE, RouteReason.LAKE_ONLY_SOURCE, table)

        counts = self._run(*lake_request("(lake-only tables)", count_query(matches, safe_value)))
        hits = dict(zip(counts.column_values("Table"), counts.column_values("Hits"), strict=True))
        evidence = {}
        for match in [match for match in matches if hits.get(match.table)][:MAX_TABLES_WITH_DETAILS]:
            decision_request, decision = lake_request(match.table, detail_query(match, safe_value))
            result = describe(decision, self._run(decision_request, decision))
            evidence[match.table] = result | table_notes(self._catalog.get(match.table), result["columns"])
        return {"checked_tables": [match.table for match in matches], "hits": hits, "evidence": evidence}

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


def table_summary(table: TableInfo) -> dict:
    summary = {
        "table": table.name,
        "tier": Tier.LAKE.value if table.is_lake_only else Tier.ANALYTICS.value,
        "analytics_retention_days": table.analytics_retention_days,
        "total_retention_days": table.total_retention_days,
    }
    if table.description:
        summary["description"] = table.description[:MAX_DESCRIPTION_CHARACTERS]
    return summary


def table_notes(table: TableInfo | None, result_columns: list[str]) -> dict:
    """The table's description and those of the result's columns, from the workspace's table metadata (ADR-0006), so
    the model reads the rows with the facts their source documents (e.g. what an event ID means). Kept short: only the
    columns in the result, each description cut to MAX_DESCRIPTION_CHARACTERS."""
    if table is None:
        return {}
    notes = {}
    if table.description:
        notes["table_description"] = table.description[:MAX_DESCRIPTION_CHARACTERS]
    column_notes = {
        column: table.column_descriptions[column][:MAX_DESCRIPTION_CHARACTERS]
        for column in result_columns
        if column in table.column_descriptions
    }
    if column_notes:
        notes["column_descriptions"] = column_notes
    return notes


def describe(decision: RouteDecision, result: QueryResult) -> dict:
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
    return description


def describe_split(parts: list[RoutedPart], results: list[QueryResult]) -> dict:
    """A query split at the Analytics retention boundary: rows of both parts, each tagged with its tier. Aggregations
    (summarize, take, top) ran once per part, so their rows are per tier, not totals."""
    columns = ["_tier"]
    for result in results:
        columns += [column for column in result.columns if column not in columns]
    rows = []
    for part, result in zip(parts, results, strict=True):
        for row in result.rows:
            values = dict(zip(result.columns, row, strict=True))
            rows.append([part.decision.tier.value] + [values.get(column) for column in columns[1:]])
    shown_rows = [[shorten(cell) for cell in row] for row in rows[:MAX_ROWS_FOR_MODEL]]
    return {
        "tier": "+".join(part.decision.tier.value for part in parts),
        "route_reason": "split_at_analytics_retention",
        "parts": [
            {
                "tier": part.decision.tier.value,
                "route_reason": part.decision.reason.value,
                "from": f"{part.request.start:%Y-%m-%dT%H:%MZ}",
                "to": f"{part.request.end:%Y-%m-%dT%H:%MZ}",
                "row_count": result.row_count,
                "latency_ms": round(result.latency_ms),
            }
            for part, result in zip(parts, results, strict=True)
        ],
        "note": "Aggregations ran once per part: rows are per tier (column _tier), not totals.",
        "columns": columns,
        "rows": shown_rows,
        "row_count": len(rows),
        "rows_truncated": len(rows) > MAX_ROWS_FOR_MODEL,
        "latency_ms": round(sum(result.latency_ms for result in results)),
    }


def shorten(cell: object) -> object:
    if isinstance(cell, str) and len(cell) > MAX_CELL_CHARACTERS:
        return cell[:MAX_CELL_CHARACTERS] + " …[truncated]"
    return cell
