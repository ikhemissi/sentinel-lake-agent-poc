"""What the agent's tools give the model: the tier and reason of each answer, escalation to the lake, and short results."""

import unittest
from datetime import UTC, datetime

from sentinel_agent.investigation import MAX_CELL_CHARACTERS, MAX_ROWS_FOR_MODEL, InvestigationTools
from sentinel_agent.query import QueryRequest, QueryResult, Tier
from sentinel_agent.table_catalog import TableInfo
from sentinel_agent.tier_router import TierRouter

NOW = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)
CATALOG = {
    "ScenarioProcessEvents_CL": TableInfo("ScenarioProcessEvents_CL", "Analytics", 90, 180),
    "ScenarioScriptArchive_CL": TableInfo("ScenarioScriptArchive_CL", "Auxiliary", 30, 365),
}


class FakeTool:
    """Returns a fixed result and remembers the requests it ran."""

    def __init__(self, tier: Tier, columns: list[str], rows: list[list]):
        self.result = QueryResult(tier, f"fake-{tier.value}", columns, rows, bytes_returned=10, latency_ms=5.0)
        self.requests: list[QueryRequest] = []

    def run(self, request: QueryRequest) -> QueryResult:
        self.requests.append(request)
        return self.result


def make_tools(analytics_rows: list[list], lake_rows: list[list]) -> tuple[InvestigationTools, FakeTool, FakeTool]:
    analytics = FakeTool(Tier.ANALYTICS, ["ProcessCommandLine"], analytics_rows)
    lake = FakeTool(Tier.LAKE, ["ProcessCommandLine"], lake_rows)
    router = TierRouter(CATALOG, {"ScenarioProcessEvents_CL": ["ProcessCommandLine"]}, now=lambda: NOW)
    tools = InvestigationTools(CATALOG, router, {Tier.ANALYTICS: analytics, Tier.LAKE: lake}, now=lambda: NOW)
    return tools, analytics, lake


class RunQueryTests(unittest.TestCase):
    def test_lake_only_table_is_read_from_the_lake_only(self):
        tools, analytics, lake = make_tools([], [["script body"]])

        answer = tools.run_query("ScenarioScriptArchive_CL", "ScenarioScriptArchive_CL", lookback_hours=24)

        self.assertEqual((answer["tier"], answer["route_reason"]), ("lake", "table_lake_only"))
        self.assertEqual((len(analytics.requests), len(lake.requests)), (0, 1))

    def test_analytics_answer_with_detail_stays_in_analytics(self):
        tools, _, lake = make_tools([["powershell -EncodedCommand AAA"]], [])

        answer = tools.run_query("ScenarioProcessEvents_CL", "ScenarioProcessEvents_CL", lookback_hours=24)

        self.assertEqual(answer["tier"], "analytics")
        self.assertNotIn("escalated_from", answer)
        self.assertEqual(len(lake.requests), 0)

    def test_empty_analytics_answer_escalates_to_the_lake(self):
        tools, _, _ = make_tools([], [["powershell -EncodedCommand AAA"]])

        answer = tools.run_query("ScenarioProcessEvents_CL", "ScenarioProcessEvents_CL", lookback_hours=24)

        self.assertEqual((answer["tier"], answer["escalated_from"]), ("lake", "analytics"))
        self.assertEqual(answer["route_reason"], "insufficient_detail")
        self.assertEqual(answer["rows"], [["powershell -EncodedCommand AAA"]])

    def test_lookback_sets_the_time_range(self):
        tools, analytics, _ = make_tools([["x"]], [])

        tools.run_query("ScenarioProcessEvents_CL", "ScenarioProcessEvents_CL", lookback_hours=48)

        request = analytics.requests[0]
        self.assertEqual((request.end - request.start).total_seconds(), 48 * 3600)

    def test_long_results_are_cut_for_the_model(self):
        long_cell = "a" * (MAX_CELL_CHARACTERS + 10)
        tools, _, _ = make_tools([[long_cell]] * (MAX_ROWS_FOR_MODEL + 5), [])

        answer = tools.run_query("ScenarioProcessEvents_CL", "ScenarioProcessEvents_CL")

        self.assertEqual(len(answer["rows"]), MAX_ROWS_FOR_MODEL)
        self.assertTrue(answer["rows_truncated"])
        self.assertTrue(answer["rows"][0][0].endswith("[truncated]"))
        self.assertEqual(answer["row_count"], MAX_ROWS_FOR_MODEL + 5)


class ListTablesTests(unittest.TestCase):
    def test_tables_are_listed_with_their_tier(self):
        tools, _, _ = make_tools([], [])

        tables = tools.list_tables("scenario")

        self.assertEqual(
            [(table["table"], table["tier"]) for table in tables],
            [("ScenarioProcessEvents_CL", "analytics"), ("ScenarioScriptArchive_CL", "lake")],
        )


if __name__ == "__main__":
    unittest.main()
