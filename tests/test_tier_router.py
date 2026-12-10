"""The tier router's rules (ADR-0003), one scenario each, with a fixed clock and no Azure call."""

import unittest
from datetime import UTC, datetime, timedelta

from sentinel_agent.query import QueryRequest, QueryResult, RouteDecision, RouteReason, Tier
from sentinel_agent.table_catalog import TableInfo
from sentinel_agent.tier_router import TierRouter

NOW = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)
CATALOG = {
    "SecurityIncident": TableInfo("SecurityIncident", "Analytics", 90, 180),
    "DeviceProcessEvents": TableInfo("DeviceProcessEvents", "Analytics", 30, 365),
    "ScriptArchive_CL": TableInfo("ScriptArchive_CL", "Auxiliary", 30, 365),
}
DETAIL_COLUMNS = {"DeviceProcessEvents": ["ProcessCommandLine"]}


def make_router() -> TierRouter:
    return TierRouter(CATALOG, DETAIL_COLUMNS, now=lambda: NOW)


def request_for(table: str, days_ago_start: float, days_ago_end: float) -> QueryRequest:
    return QueryRequest(
        table=table,
        kql=f"{table} | take 10",
        start=NOW - timedelta(days=days_ago_start),
        end=NOW - timedelta(days=days_ago_end),
    )


def analytics_result(columns: list[str], rows: list[list]) -> QueryResult:
    return QueryResult(Tier.ANALYTICS, "test", columns, rows, bytes_returned=0, latency_ms=0)


class RouteTests(unittest.TestCase):
    def test_lake_only_table_goes_to_the_lake(self):
        decision = make_router().route(request_for("ScriptArchive_CL", days_ago_start=2, days_ago_end=1))

        self.assertEqual(decision, RouteDecision(Tier.LAKE, RouteReason.TABLE_LAKE_ONLY, "ScriptArchive_CL"))

    def test_range_starting_before_analytics_retention_goes_to_the_lake(self):
        decision = make_router().route(request_for("DeviceProcessEvents", days_ago_start=45, days_ago_end=40))

        self.assertEqual(decision.tier, Tier.LAKE)
        self.assertEqual(decision.reason, RouteReason.OUTSIDE_ANALYTICS_RETENTION)

    def test_range_entirely_within_the_mirroring_delay_stays_in_analytics(self):
        decision = make_router().route(request_for("SecurityIncident", days_ago_start=1 / 24, days_ago_end=0))

        self.assertEqual(decision.tier, Tier.ANALYTICS)
        self.assertEqual(decision.reason, RouteReason.TOO_RECENT_FOR_LAKE)

    def test_range_within_analytics_retention_goes_to_analytics_first(self):
        decision = make_router().route(request_for("SecurityIncident", days_ago_start=7, days_ago_end=1))

        self.assertEqual(decision.tier, Tier.ANALYTICS)
        self.assertEqual(decision.reason, RouteReason.ANALYTICS_FIRST)

    def test_lake_only_rule_wins_over_the_recent_data_rule(self):
        decision = make_router().route(request_for("ScriptArchive_CL", days_ago_start=1 / 24, days_ago_end=0))

        self.assertEqual(decision.reason, RouteReason.TABLE_LAKE_ONLY)

    def test_retention_rule_wins_over_the_recent_data_rule(self):
        decision = make_router().route(request_for("DeviceProcessEvents", days_ago_start=60, days_ago_end=0))

        self.assertEqual(decision.reason, RouteReason.OUTSIDE_ANALYTICS_RETENTION)

    def test_range_ending_now_but_starting_earlier_goes_to_analytics_first(self):
        decision = make_router().route(request_for("SecurityIncident", days_ago_start=1, days_ago_end=0))

        self.assertEqual(decision.reason, RouteReason.ANALYTICS_FIRST)

    def test_unknown_table_goes_to_analytics_first(self):
        decision = make_router().route(request_for("NotInCatalog", days_ago_start=7, days_ago_end=1))

        self.assertEqual(decision.reason, RouteReason.ANALYTICS_FIRST)


class EscalationTests(unittest.TestCase):
    def setUp(self):
        self.router = make_router()
        self.request = request_for("DeviceProcessEvents", days_ago_start=7, days_ago_end=1)
        self.decision = self.router.route(self.request)

    def test_empty_analytics_result_escalates_to_the_lake(self):
        escalation = self.router.escalate(self.request, self.decision, analytics_result(["ProcessCommandLine"], []))

        self.assertEqual(escalation.tier, Tier.LAKE)
        self.assertEqual(escalation.reason, RouteReason.INSUFFICIENT_DETAIL)

    def test_missing_detail_column_values_escalate_to_the_lake(self):
        result = analytics_result(["DeviceName", "ProcessCommandLine"], [["host-1", ""], ["host-2", None]])

        escalation = self.router.escalate(self.request, self.decision, result)

        self.assertEqual(escalation.reason, RouteReason.INSUFFICIENT_DETAIL)

    def test_result_with_detail_does_not_escalate(self):
        result = analytics_result(["DeviceName", "ProcessCommandLine"], [["host-1", "powershell -enc ..."]])

        self.assertIsNone(self.router.escalate(self.request, self.decision, result))

    def test_recent_range_does_not_escalate_because_the_lake_lags(self):
        recent_request = request_for("DeviceProcessEvents", days_ago_start=1 / 24, days_ago_end=0)
        recent_decision = self.router.route(recent_request)

        escalation = self.router.escalate(recent_request, recent_decision, analytics_result([], []))

        self.assertIsNone(escalation)

    def test_lake_decision_is_never_escalated(self):
        lake_request = request_for("ScriptArchive_CL", days_ago_start=7, days_ago_end=1)
        lake_decision = self.router.route(lake_request)

        self.assertIsNone(self.router.escalate(lake_request, lake_decision, analytics_result([], [])))


if __name__ == "__main__":
    unittest.main()
