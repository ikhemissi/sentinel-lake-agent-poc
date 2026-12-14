"""Turning API responses into QueryResults and the table catalogue, with sample payloads in the documented formats."""

import unittest
from datetime import UTC, datetime

from sentinel_agent.http_client import JsonResponse
from sentinel_agent.query import QueryRequest, Tier
from sentinel_agent.query_tools import iso_interval, parse_hunting_response, parse_log_analytics_response
from sentinel_agent.table_catalog import parse_tables


class LogAnalyticsResponseTests(unittest.TestCase):
    def test_first_table_becomes_columns_and_rows(self):
        body = {
            "tables": [
                {
                    "name": "PrimaryResult",
                    "columns": [{"name": "IncidentNumber", "type": "int"}, {"name": "Title", "type": "string"}],
                    "rows": [[1, "Suspicious PowerShell"]],
                }
            ]
        }

        result = parse_log_analytics_response(JsonResponse(body, bytes_returned=120, latency_ms=42.0))

        self.assertEqual(result.tier, Tier.ANALYTICS)
        self.assertEqual(result.columns, ["IncidentNumber", "Title"])
        self.assertEqual(result.rows, [[1, "Suspicious PowerShell"]])
        self.assertEqual((result.bytes_returned, result.latency_ms), (120, 42.0))

    def test_response_without_tables_is_an_empty_result(self):
        result = parse_log_analytics_response(JsonResponse({}, bytes_returned=2, latency_ms=1.0))

        self.assertEqual(result.row_count, 0)


class HuntingResponseTests(unittest.TestCase):
    def test_rows_follow_the_schema_column_order(self):
        body = {
            "schema": [{"name": "ProbeId", "type": "String"}, {"name": "Message", "type": "String"}],
            "results": [{"Message": "lake probe row 1", "ProbeId": "abc"}],
        }

        result = parse_hunting_response(JsonResponse(body, bytes_returned=200, latency_ms=900.0))

        self.assertEqual(result.tier, Tier.LAKE)
        self.assertEqual(result.columns, ["ProbeId", "Message"])
        self.assertEqual(result.rows, [["abc", "lake probe row 1"]])

    def test_schema_without_results_is_an_empty_result(self):
        body = {"schema": [{"name": "TenantId", "type": "String"}], "results": []}

        result = parse_hunting_response(JsonResponse(body, bytes_returned=50, latency_ms=10.0))

        self.assertEqual((result.columns, result.row_count), (["TenantId"], 0))


class TimeRangeTests(unittest.TestCase):
    def test_time_range_is_sent_as_an_iso_interval(self):
        request = QueryRequest(
            table="SecurityIncident",
            kql="SecurityIncident",
            start=datetime(2026, 9, 1, tzinfo=UTC),
            end=datetime(2026, 12, 1, 6, 30, tzinfo=UTC),
        )

        self.assertEqual(iso_interval(request), "2026-09-01T00:00:00Z/2026-12-01T06:30:00Z")


class TableCatalogTests(unittest.TestCase):
    def test_auxiliary_plan_marks_a_lake_only_table(self):
        body = {
            "value": [
                {
                    "name": "LakeProbe_CL",
                    "properties": {"plan": "Auxiliary", "retentionInDays": 30, "totalRetentionInDays": 365},
                },
                {
                    "name": "SecurityIncident",
                    "properties": {"plan": "Analytics", "retentionInDays": 90, "totalRetentionInDays": 180},
                },
            ]
        }

        catalog = parse_tables(body)

        self.assertTrue(catalog["LakeProbe_CL"].is_lake_only)
        self.assertFalse(catalog["SecurityIncident"].is_lake_only)
        self.assertEqual(catalog["SecurityIncident"].total_retention_days, 180)

    def test_columns_include_the_standard_ones(self):
        body = {
            "value": [
                {
                    "name": "Dns_CL",
                    "properties": {
                        "schema": {
                            "columns": [{"name": "QueryName", "type": "string"}],
                            "standardColumns": [{"name": "TenantId", "type": "guid"}],
                        }
                    },
                }
            ]
        }

        self.assertEqual(parse_tables(body)["Dns_CL"].columns, ("QueryName", "TenantId"))

    def test_table_and_column_descriptions_are_kept(self):
        body = {
            "value": [
                {
                    "name": "WindowsSecurityEvents_CL",
                    "properties": {
                        "schema": {
                            "description": "Windows security events; EventID 4624 is a successful logon",
                            "columns": [
                                {"name": "EventID", "type": "int", "description": "4624 logon, 4688 process created"},
                                {"name": "Computer", "type": "string"},
                            ],
                            "standardColumns": [{"name": "TenantId", "type": "guid", "description": "The workspace"}],
                        }
                    },
                }
            ]
        }

        table = parse_tables(body)["WindowsSecurityEvents_CL"]

        self.assertEqual(table.description, "Windows security events; EventID 4624 is a successful logon")
        self.assertEqual(
            table.column_descriptions, {"EventID": "4624 logon, 4688 process created", "TenantId": "The workspace"}
        )


if __name__ == "__main__":
    unittest.main()
