"""The tier router's rules (ADR-0003), one scenario each, with a fixed clock and no Azure call."""

import unittest
from datetime import UTC, datetime, timedelta

from sentinel_agent.query import QueryRequest, RouteReason, Tier
from sentinel_agent.table_catalog import TableInfo
from sentinel_agent.tier_router import TierRouter

NOW = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)
CATALOG = {
    "SecurityIncident": TableInfo("SecurityIncident", "Analytics", 90, 180),
    "DeviceProcessEvents": TableInfo("DeviceProcessEvents", "Analytics", 30, 365),
    "ScriptArchive_CL": TableInfo("ScriptArchive_CL", "Auxiliary", 30, 365),
}


def plan_for(table: str, days_ago_start: float, days_ago_end: float) -> list[tuple[Tier, RouteReason, float, float]]:
    """The plan as (tier, reason, days ago at start, days ago at end) for readable assertions."""
    request = QueryRequest(
        table=table,
        kql=f"{table} | take 10",
        start=NOW - timedelta(days=days_ago_start),
        end=NOW - timedelta(days=days_ago_end),
    )
    parts = TierRouter(CATALOG, now=lambda: NOW).plan(request)
    return [
        (
            part.decision.tier,
            part.decision.reason,
            (NOW - part.request.start) / timedelta(days=1),
            (NOW - part.request.end) / timedelta(days=1),
        )
        for part in parts
    ]


class PlanTests(unittest.TestCase):
    def test_lake_only_table_goes_to_the_lake(self):
        self.assertEqual(plan_for("ScriptArchive_CL", 2, 1), [(Tier.LAKE, RouteReason.TABLE_LAKE_ONLY, 2, 1)])

    def test_range_inside_analytics_retention_goes_to_analytics_only(self):
        self.assertEqual(plan_for("SecurityIncident", 7, 0), [(Tier.ANALYTICS, RouteReason.ANALYTICS_FIRST, 7, 0)])

    def test_range_crossing_the_retention_is_split_analytics_first(self):
        plan = plan_for("DeviceProcessEvents", 45, 0)

        self.assertEqual(
            plan,
            [
                (Tier.ANALYTICS, RouteReason.ANALYTICS_FIRST, 30, 0),
                (Tier.LAKE, RouteReason.OUTSIDE_ANALYTICS_RETENTION, 45, 30),
            ],
        )

    def test_range_entirely_older_than_the_retention_goes_to_the_lake(self):
        self.assertEqual(
            plan_for("DeviceProcessEvents", 60, 40), [(Tier.LAKE, RouteReason.OUTSIDE_ANALYTICS_RETENTION, 60, 40)]
        )

    def test_range_entirely_within_the_mirroring_delay_is_marked_too_recent(self):
        self.assertEqual(
            plan_for("SecurityIncident", 1 / 24, 0), [(Tier.ANALYTICS, RouteReason.TOO_RECENT_FOR_LAKE, 1 / 24, 0)]
        )

    def test_lake_only_rule_wins_over_the_recent_data_rule(self):
        self.assertEqual(plan_for("ScriptArchive_CL", 1 / 24, 0)[0][1], RouteReason.TABLE_LAKE_ONLY)

    def test_unknown_table_goes_to_analytics_first(self):
        self.assertEqual(plan_for("NotInCatalog", 400, 0), [(Tier.ANALYTICS, RouteReason.ANALYTICS_FIRST, 400, 0)])


if __name__ == "__main__":
    unittest.main()
