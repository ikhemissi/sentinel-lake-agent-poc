"""What the agent's tools give the model: the tier and reason of each answer, the lake expansion for an entity, and
short results."""

import unittest
from datetime import UTC, datetime

from sentinel_tools.investigation import MAX_CELL_CHARACTERS, MAX_ROWS_FOR_MODEL, InvestigationTools
from sentinel_tools.lake_expansion import MAX_TABLES_WITH_DETAILS, TableMatch, tables_to_detail
from sentinel_tools.query import QueryRequest, QueryResult, Tier
from sentinel_tools.table_catalog import TableInfo
from sentinel_tools.tier_router import TierRouter

NOW = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)
CATALOG = {
    "ScenarioProcessEvents_CL": TableInfo(
        "ScenarioProcessEvents_CL", "Analytics", 90, 180, ("TimeGenerated", "DeviceName")
    ),
    "FirewallTraffic_CL": TableInfo("FirewallTraffic_CL", "Auxiliary", 30, 365, ("TimeGenerated", "SourceHostName")),
    "Dns_CL": TableInfo("Dns_CL", "Auxiliary", 30, 365, ("TimeGenerated", "SrcHostName", "QueryName")),
    "Backup_CL": TableInfo("Backup_CL", "Auxiliary", 30, 365, ("TimeGenerated", "JobId")),
    "ASimNetworkSessionLogs": TableInfo(
        "ASimNetworkSessionLogs",
        "Auxiliary",
        0,
        90,
        ("TimeGenerated", "EventSchemaVersion", "SrcHostname", "DstIpAddr"),
    ),
    "WindowsEvents_CL": TableInfo(
        "WindowsEvents_CL",
        "Analytics",
        90,
        180,
        ("TimeGenerated", "EventID", "Computer"),
        description="Windows security events",
        column_descriptions={"EventID": "4624 is a successful logon", "Computer": "The host"},
    ),
}


class FakeTool:
    """Answers each query with the result its matcher chooses, and remembers the queries."""

    def __init__(self, tier: Tier, answer):
        self.tier = tier
        self.answer = answer
        self.requests: list[QueryRequest] = []

    def run(self, request: QueryRequest) -> QueryResult:
        self.requests.append(request)
        columns, rows = self.answer(request)
        return QueryResult(self.tier, f"fake-{self.tier.value}", columns, rows, bytes_returned=10, latency_ms=5.0)


def make_tools(analytics_answer, lake_answer) -> tuple[InvestigationTools, FakeTool, FakeTool]:
    analytics = FakeTool(Tier.ANALYTICS, analytics_answer)
    lake = FakeTool(Tier.LAKE, lake_answer)
    router = TierRouter(CATALOG, now=lambda: NOW)
    tools = InvestigationTools(CATALOG, router, {Tier.ANALYTICS: analytics, Tier.LAKE: lake}, now=lambda: NOW)
    return tools, analytics, lake


def no_rows(_request):
    return ["ProcessCommandLine"], []


class RunQueryTests(unittest.TestCase):
    def test_lake_only_table_is_read_from_the_lake_only(self):
        tools, analytics, lake = make_tools(no_rows, lambda _: (["SourceHostName"], [["fin-ws-042"]]))

        answer = tools.run_query("FirewallTraffic_CL", "FirewallTraffic_CL", lookback_hours=24)

        self.assertEqual((answer["tier"], answer["route_reason"]), ("lake", "table_lake_only"))
        self.assertEqual((len(analytics.requests), len(lake.requests)), (0, 1))

    def test_empty_analytics_answer_is_not_retried_in_the_lake(self):
        tools, _, lake = make_tools(no_rows, no_rows)

        answer = tools.run_query("ScenarioProcessEvents_CL", "ScenarioProcessEvents_CL", lookback_hours=24)

        self.assertEqual((answer["tier"], answer["row_count"]), ("analytics", 0))
        self.assertEqual(len(lake.requests), 0)

    def test_range_beyond_analytics_retention_is_split_and_tagged_by_tier(self):
        tools, analytics, lake = make_tools(
            lambda _: (["DeviceName", "Count"], [["fin-ws-042", 3]]),
            lambda _: (["Count", "DeviceName"], [[7, "fin-ws-042"]]),
        )

        answer = tools.run_query("ScenarioProcessEvents_CL", "ScenarioProcessEvents_CL", lookback_hours=120 * 24)

        self.assertEqual(answer["tier"], "analytics+lake")
        self.assertEqual(
            [part["route_reason"] for part in answer["parts"]], ["analytics_first", "outside_analytics_retention"]
        )
        self.assertEqual(answer["columns"], ["_tier", "DeviceName", "Count"])
        self.assertEqual(answer["rows"], [["analytics", "fin-ws-042", 3], ["lake", "fin-ws-042", 7]])
        self.assertEqual(analytics.requests[0].start, lake.requests[0].end)

    def test_lookback_sets_the_time_range(self):
        tools, analytics, _ = make_tools(lambda _: (["x"], [["x"]]), no_rows)

        tools.run_query("ScenarioProcessEvents_CL", "ScenarioProcessEvents_CL", lookback_hours=48)

        request = analytics.requests[0]
        self.assertEqual((request.end - request.start).total_seconds(), 48 * 3600)

    def test_answer_carries_the_table_description_and_those_of_the_result_columns(self):
        tools, _, _ = make_tools(lambda _: (["EventID"], [[4624]]), no_rows)

        answer = tools.run_query("WindowsEvents_CL", "WindowsEvents_CL | project EventID")

        self.assertEqual(answer["table_description"], "Windows security events")
        self.assertEqual(answer["column_descriptions"], {"EventID": "4624 is a successful logon"})

    def test_long_results_are_cut_for_the_model(self):
        long_cell = "a" * (MAX_CELL_CHARACTERS + 10)
        tools, _, _ = make_tools(lambda _: (["x"], [[long_cell]] * (MAX_ROWS_FOR_MODEL + 5)), no_rows)

        answer = tools.run_query("ScenarioProcessEvents_CL", "ScenarioProcessEvents_CL")

        self.assertEqual(len(answer["rows"]), MAX_ROWS_FOR_MODEL)
        self.assertTrue(answer["rows_truncated"])
        self.assertTrue(answer["rows"][0][0].endswith("[truncated]"))


def lake_with_firewall_hits(request: QueryRequest):
    if request.kql.startswith("union"):
        return ["Table", "Hits"], [["FirewallTraffic_CL", 3]]
    return ["SourceHostName"], [["fin-ws-042"]] * 3


class ExpandToLakeTests(unittest.TestCase):
    def test_only_lake_only_tables_with_a_host_column_are_checked(self):
        tools, analytics, _ = make_tools(no_rows, lake_with_firewall_hits)

        answer = tools.expand_to_lake("host", "fin-ws-042", reason="no network evidence")

        self.assertEqual(answer["checked_tables"], ["ASimNetworkSessionLogs", "Dns_CL", "FirewallTraffic_CL"])
        self.assertEqual(len(analytics.requests), 0)

    def test_an_asim_table_is_searched_by_its_asim_columns(self):
        tools, _, lake = make_tools(no_rows, lake_with_firewall_hits)

        tools.expand_to_lake("host", "fin-ws-042")

        self.assertIn('SrcHostname has "fin-ws-042"', lake.requests[0].kql)

    def test_one_count_query_then_details_only_for_tables_with_hits(self):
        tools, _, lake = make_tools(no_rows, lake_with_firewall_hits)

        answer = tools.expand_to_lake("host", "fin-ws-042")

        self.assertEqual(answer["hits"], {"FirewallTraffic_CL": 3})
        self.assertEqual(list(answer["evidence"]), ["FirewallTraffic_CL"])
        self.assertEqual(answer["evidence"]["FirewallTraffic_CL"]["route_reason"], "lake_only_source")
        self.assertEqual(len(lake.requests), 2)
        self.assertIn('SourceHostName has "fin-ws-042"', lake.requests[0].kql)

    def test_details_go_to_the_tables_with_the_fewest_hits(self):
        noisy_tables = [f"A{index}Syslog_CL" for index in range(MAX_TABLES_WITH_DETAILS)]
        matches = [TableMatch(name, ("Computer",)) for name in [*noisy_tables, "NetBackupJobs_CL", "Quiet_CL"]]
        hits = {name: 240 for name in noisy_tables} | {"NetBackupJobs_CL": 2}

        chosen = [match.table for match in tables_to_detail(matches, hits)]

        self.assertEqual(chosen[0], "NetBackupJobs_CL")
        self.assertEqual(len(chosen), MAX_TABLES_WITH_DETAILS)
        self.assertNotIn("Quiet_CL", chosen)

    def test_value_with_kql_syntax_is_refused(self):
        tools, _, lake = make_tools(no_rows, lake_with_firewall_hits)

        with self.assertRaises(ValueError):
            tools.expand_to_lake("host", 'x" or 1==1 or "')
        self.assertEqual(len(lake.requests), 0)

    def test_unknown_entity_type_is_refused(self):
        tools, _, _ = make_tools(no_rows, lake_with_firewall_hits)

        with self.assertRaises(ValueError):
            tools.expand_to_lake("process", "powershell.exe")


class ListTablesTests(unittest.TestCase):
    def test_tables_are_listed_with_their_tier(self):
        tools, _, _ = make_tools(no_rows, no_rows)

        tables = tools.list_tables("_CL")

        self.assertEqual(
            tables[1], {"table": "Dns_CL", "tier": "lake", "analytics_retention_days": 30, "total_retention_days": 365}
        )


if __name__ == "__main__":
    unittest.main()
