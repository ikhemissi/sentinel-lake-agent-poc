"""Decides, in code, which tier a query on one table runs on: Analytics first, the data lake only when the table is
lake only or the time range starts before the table's Analytics retention. Rules and their order: ADR-0003.
Looking for evidence in *other*, lake-only tables is a separate step: lake_expansion.py."""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from sentinel_agent.query import QueryRequest, RouteDecision, RouteReason, Tier
from sentinel_agent.table_catalog import TableInfo

# New data reaches the lake 90 to 120 minutes after ingestion (GOTCHAS G5): take the upper bound.
DEFAULT_MIRRORING_DELAY = timedelta(minutes=120)


class TierRouter:
    def __init__(
        self,
        catalog: dict[str, TableInfo],
        mirroring_delay: timedelta = DEFAULT_MIRRORING_DELAY,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ):
        self._catalog = catalog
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

    def _starts_before_analytics_retention(self, request: QueryRequest, table: TableInfo) -> bool:
        analytics_window_start = self._now() - timedelta(days=table.analytics_retention_days)
        return request.start < analytics_window_start

    def _is_too_recent_for_lake(self, request: QueryRequest) -> bool:
        # Only a range entirely newer than the mirroring delay has nothing in the lake; a range ending now still has
        # its older part there.
        return request.start > self._now() - self._mirroring_delay
