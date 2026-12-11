"""Entity column detection (ADR-0006 T3): ASIM field names, column-name patterns, look-alike names, and the guarantee
that only columns of the given schema come back, checked on real table schemas recorded as fixtures."""

import json
import unittest
from pathlib import Path

from sentinel_agent.entity_columns import detect_entity_columns
from sentinel_agent.lake_expansion import ENTITY_COLUMNS, EntityType

REPOSITORY = Path(__file__).resolve().parents[1]
SCHEMAS_DIR = REPOSITORY / "tests" / "fixtures" / "table_schemas"
SECURITY_SOURCES = json.loads((REPOSITORY / "infra" / "security-sources.json").read_text())


def load_schema(file_name: str) -> dict:
    return json.loads((SCHEMAS_DIR / file_name).read_text())


def all_schemas() -> list[dict]:
    return [json.loads(path.read_text()) for path in sorted(SCHEMAS_DIR.glob("*.json"))]


class AsimTableTests(unittest.TestCase):
    def test_asim_network_session_columns_are_found_by_their_asim_names(self):
        columns = tuple(load_schema("ASimNetworkSessionLogs.json")["columns"])

        found = detect_entity_columns(columns)

        self.assertIn("SrcIpAddr", found[EntityType.IP])
        self.assertIn("DstIpAddr", found[EntityType.IP])
        self.assertIn("SrcHostname", found[EntityType.HOST])
        self.assertIn("SrcUsername", found[EntityType.USER])
        self.assertIn("DstHostname", found[EntityType.DOMAIN])

    def test_asim_fields_that_only_look_like_entities_are_ignored_in_an_asim_table(self):
        columns = ("EventSchemaVersion", "SrcIpAddr", "EventReportUrl", "SrcUserId", "SrcUsernameType")

        found = detect_entity_columns(columns)

        self.assertEqual(found[EntityType.IP], ("SrcIpAddr",))
        self.assertEqual(found[EntityType.DOMAIN], ())
        self.assertEqual(found[EntityType.USER], ())


class CefTableTests(unittest.TestCase):
    def test_common_security_log_columns_are_found_by_patterns(self):
        columns = tuple(load_schema("CommonSecurityLog.json")["columns"])

        found = detect_entity_columns(columns)

        self.assertIn("SourceIP", found[EntityType.IP])
        self.assertIn("DestinationIP", found[EntityType.IP])
        self.assertIn("SourceHostName", found[EntityType.HOST])
        self.assertIn("SourceUserName", found[EntityType.USER])
        self.assertIn("RequestURL", found[EntityType.DOMAIN])

    def test_destination_host_name_counts_as_host_and_domain(self):
        found = detect_entity_columns(("SourceHostName", "DestinationHostName"))

        self.assertEqual(found[EntityType.HOST], ("SourceHostName", "DestinationHostName"))
        self.assertEqual(found[EntityType.DOMAIN], ("DestinationHostName",))

    def test_windows_account_domains_are_not_internet_domains(self):
        found = detect_entity_columns(("SourceNTDomain", "AccountDomain", "SubjectDomainName", "DestinationDnsDomain"))

        self.assertEqual(found[EntityType.DOMAIN], ("DestinationDnsDomain",))


class NoEntityTests(unittest.TestCase):
    def test_a_table_without_entity_columns_gives_empty_lists_for_every_type(self):
        found = detect_entity_columns(("TimeGenerated", "EventID", "Message", "SeverityLevel"))

        self.assertEqual(found, {entity_type: () for entity_type in EntityType})

    def test_names_that_look_like_entities_but_are_not_are_ignored(self):
        look_alikes = (
            "HostCustomEntity",
            "UserAgent",
            "UserType",
            "RemoteIPType",
            "RemoteIPCountry",
            "DeviceCustomIPv6Address1Label",
            "QueryType",
            "SourceMACAddress",
            "AccountSid",
        )

        found = detect_entity_columns(look_alikes)

        self.assertEqual(found, {entity_type: () for entity_type in EntityType})


class SchemaSafetyTests(unittest.TestCase):
    def test_every_detected_column_exists_in_the_input_schema(self):
        for schema in all_schemas():
            columns = tuple(schema["columns"])
            with self.subTest(table=schema["table"]):
                found = detect_entity_columns(columns)

                for names in found.values():
                    self.assertTrue(set(names) <= set(columns))


class FixedListTests(unittest.TestCase):
    def test_detection_finds_every_fixed_list_column_of_the_security_source_families(self):
        for family, family_columns in SECURITY_SOURCES["families"].items():
            columns = tuple(column["name"] for column in family_columns)
            with self.subTest(family=family):
                found = detect_entity_columns(columns)

                for entity_type, fixed_columns in ENTITY_COLUMNS.items():
                    expected = {column for column in fixed_columns if column in columns}
                    self.assertTrue(expected <= set(found[entity_type]), entity_type)


class FixtureTests(unittest.TestCase):
    def test_family_fixtures_match_infra_security_sources(self):
        for family, family_columns in SECURITY_SOURCES["families"].items():
            with self.subTest(family=family):
                schema = load_schema(f"family-{family}.json")

                self.assertEqual(schema["columns"], [column["name"] for column in family_columns])

    def test_labelled_columns_exist_in_their_fixture(self):
        for schema in all_schemas():
            with self.subTest(table=schema["table"]):
                labelled = schema["labelled_entity_columns"]

                self.assertEqual(set(labelled), {entity_type.value for entity_type in EntityType})
                for names in labelled.values():
                    self.assertTrue(set(names) <= set(schema["columns"]))


if __name__ == "__main__":
    unittest.main()
