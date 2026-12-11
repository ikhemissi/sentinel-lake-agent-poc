"""Decides, in code, which tier each part of a query on one table runs on (ADR-0003): a lake-only table goes to the
lake; otherwise the part of the time range inside the table's Analytics retention goes to the Analytics tier and only
the older part to the lake. Looking for evidence in *other*, lake-only tables is a separate step: lake_expansion.py."""

from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta

from sentinel_agent.query import QueryRequest, RouteDecision, RouteReason, Tier
from sentinel_agent.table_catalog import TableInfo

# New data reaches the lake 90 to 120 minutes after ingestion (GOTCHAS G5): take the upper bound.
DEFAULT_MIRRORING_DELAY = timedelta(minutes=120)


@dataclass(frozen=True)
class RoutedPart:
    """One part of a query's time range and the tier it runs on."""

    request: QueryRequest
    decision: RouteDecision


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

    def plan(self, request: QueryRequest) -> list[RoutedPart]:
        """The parts to run, Analytics first. Two parts only when the range crosses the Analytics retention boundary."""
        table = self._catalog.get(request.table)
        if table is not None and table.is_lake_only:
            return [self._part(request, Tier.LAKE, RouteReason.TABLE_LAKE_ONLY)]
        if table is None:
            return [self._analytics_part(request)]

        boundary = self._now() - timedelta(days=table.analytics_retention_days)
        if request.end <= boundary:
            return [self._part(request, Tier.LAKE, RouteReason.OUTSIDE_ANALYTICS_RETENTION)]
        if request.start >= boundary:
            return [self._analytics_part(request)]
        recent_part = replace(request, start=boundary)
        older_part = replace(request, end=boundary)
        return [
            self._analytics_part(recent_part),
            self._part(older_part, Tier.LAKE, RouteReason.OUTSIDE_ANALYTICS_RETENTION),
        ]

    def _analytics_part(self, request: QueryRequest) -> RoutedPart:
        # Only a range entirely newer than the mirroring delay has nothing in the lake: say so in the reason.
        too_recent = request.start > self._now() - self._mirroring_delay
        reason = RouteReason.TOO_RECENT_FOR_LAKE if too_recent else RouteReason.ANALYTICS_FIRST
        return self._part(request, Tier.ANALYTICS, reason)

    def _part(self, request: QueryRequest, tier: Tier, reason: RouteReason) -> RoutedPart:
        return RoutedPart(request, RouteDecision(tier, reason, request.table))
