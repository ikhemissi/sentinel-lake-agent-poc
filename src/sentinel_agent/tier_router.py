"""Decides, in code, which tier a query runs on: Analytics first, the data lake only when the data can't be in the
Analytics tier or the Analytics answer lacks detail. Rules and their order: ADR-0003."""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from sentinel_agent.query import QueryRequest, QueryResult, RouteDecision, RouteReason, Tier
from sentinel_agent.table_catalog import TableInfo

# New data reaches the lake 90 to 120 minutes after ingestion (GOTCHAS G5): take the upper bound.
DEFAULT_MIRRORING_DELAY = timedelta(minutes=120)


class TierRouter:
    def __init__(
        self,
        catalog: dict[str, TableInfo],
        detail_columns: dict[str, list[str]] | None = None,
        mirroring_delay: timedelta = DEFAULT_MIRRORING_DELAY,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ):
        self._catalog = catalog
        self._detail_columns = detail_columns or {}
        self._mirroring_delay = mirroring_delay
        self._now = now

    def route(self, request: QueryRequest) -> RouteDecision:
        table = self._catalog.get(request.table)
        if table is not None and table.is_lake_only:
            return RouteDecision(Tier.LAKE, RouteReason.TABLE_LAKE_ONLY, request.table)
        if table is not None and self._starts_before_analytics_retention(request, table):
            return RouteDecision(Tier.LAKE, RouteReason.OUTSIDE_ANALYTICS_RETENTION, request.table)
        if self._is_too_recent_for_lake(request):
            return RouteDecision(Tier.ANALYTICS, RouteReason.TOO_RECENT_FOR_LAKE, request.table)
        return RouteDecision(Tier.ANALYTICS, RouteReason.ANALYTICS_FIRST, request.table)

    def escalate(self, request: QueryRequest, decision: RouteDecision, result: QueryResult) -> RouteDecision | None:
        """Rule 5: after an Analytics answer, go to the lake when it has no rows or lacks the table's detail columns."""
        if decision.tier != Tier.ANALYTICS or self._is_too_recent_for_lake(request):
            return None
        if result.row_count > 0 and self._has_detail(request.table, result):
            return None
        return RouteDecision(Tier.LAKE, RouteReason.INSUFFICIENT_DETAIL, request.table)

    def _starts_before_analytics_retention(self, request: QueryRequest, table: TableInfo) -> bool:
        analytics_window_start = self._now() - timedelta(days=table.analytics_retention_days)
        return request.start < analytics_window_start

    def _is_too_recent_for_lake(self, request: QueryRequest) -> bool:
        # Only a range entirely newer than the mirroring delay has nothing in the lake; a range ending now still has
        # its older part there.
        return request.start > self._now() - self._mirroring_delay

    def _has_detail(self, table_name: str, result: QueryResult) -> bool:
        required_columns = self._detail_columns.get(table_name, [])
        for column in required_columns:
            values = result.column_values(column)
            if not any(value not in (None, "") for value in values):
                return False
        return True
