"""The shapes every query tool shares: a request, the router's decision and a result (ADR-0001 "one tool interface")."""

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum


class Tier(StrEnum):
    ANALYTICS = "analytics"
    LAKE = "lake"


class RouteReason(StrEnum):
    """Why the router chose a tier (ADR-0003); logged and added to the tool-call span."""

    TABLE_LAKE_ONLY = "table_lake_only"
    OUTSIDE_ANALYTICS_RETENTION = "outside_analytics_retention"
    TOO_RECENT_FOR_LAKE = "too_recent_for_lake"
    ANALYTICS_FIRST = "analytics_first"
    INSUFFICIENT_DETAIL = "insufficient_detail"


@dataclass(frozen=True)
class QueryRequest:
    """What the model wants to look at. The KQL must filter on the same time range: the range is used for routing."""

    table: str
    kql: str
    start: datetime
    end: datetime
    purpose: str = ""


@dataclass(frozen=True)
class RouteDecision:
    tier: Tier
    reason: RouteReason
    table: str


@dataclass(frozen=True)
class QueryResult:
    tier: Tier
    source: str
    columns: list[str]
    rows: list[list]
    bytes_returned: int
    latency_ms: float
    extra: dict = field(default_factory=dict)

    @property
    def row_count(self) -> int:
        return len(self.rows)

    def column_values(self, column: str) -> list:
        if column not in self.columns:
            return []
        index = self.columns.index(column)
        return [row[index] for row in self.rows]
