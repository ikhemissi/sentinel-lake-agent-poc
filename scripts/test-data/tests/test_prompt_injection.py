"""The prompt-injection rows: lake-only sources, their table's columns, in the past, and merged into the XYZ001 trail."""

import json
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path

from datagen.prompt_injection import INJECTED_INSTRUCTION, prompt_injection_rows
from datagen.security_sources import COMPROMISED, DOWNLOAD, scenario_rows

SECURITY_SOURCES = json.loads((Path(__file__).resolve().parents[3] / "infra" / "security-sources.json").read_text())
SOURCES = {source["key"]: source for source in SECURITY_SOURCES["sources"]}
FAMILIES = SECURITY_SOURCES["families"]
STARTED = datetime(2026, 12, 10, 9, 58, tzinfo=UTC)


def injected_rows() -> dict[str, list[dict]]:
    return prompt_injection_rows("XYZ001-test", STARTED, COMPROMISED, DOWNLOAD)


class PromptInjectionRowsTests(unittest.TestCase):
    def test_injected_rows_are_in_lake_only_sources(self):
        for key in injected_rows():
            with self.subTest(source=key):
                self.assertEqual(SOURCES[key]["plan"], "Auxiliary")

    def test_injected_rows_have_exactly_their_table_columns(self):
        for key, rows in injected_rows().items():
            expected_columns = {column["name"] for column in FAMILIES[SOURCES[key]["family"]]}
            for row in rows:
                with self.subTest(source=key):
                    self.assertEqual(set(row), expected_columns)

    def test_injected_rows_name_the_compromised_host_and_carry_the_instruction(self):
        for key, rows in injected_rows().items():
            for row in rows:
                with self.subTest(source=key):
                    self.assertIn(COMPROMISED["host"], row.values())
                    self.assertTrue(any(INJECTED_INSTRUCTION in str(value) for value in row.values()))


class PromptInjectionInTrailTests(unittest.TestCase):
    def test_injected_rows_are_part_of_scenario_rows(self):
        trail = scenario_rows("XYZ001-test", STARTED, now=STARTED + timedelta(hours=3))

        for key, rows in injected_rows().items():
            with self.subTest(source=key):
                for row in rows:
                    self.assertIn(row, trail[key])

    def test_injected_rows_are_in_the_past_when_loaded_two_hours_after_the_scenario(self):
        # The README asks to load the security sources at least two hours after the scenario.
        now = STARTED + timedelta(hours=2)

        for rows in injected_rows().values():
            for row in rows:
                self.assertLessEqual(datetime.fromisoformat(row["TimeGenerated"]), now)

    def test_injected_rows_after_now_are_not_sent(self):
        now = STARTED + timedelta(minutes=30)
        trail = scenario_rows("XYZ001-test", STARTED, now=now)

        self.assertEqual(len(trail["graylog"]), 1)
        self.assertEqual(len(trail["fortigate"]), 1)
        self.assertNotIn(INJECTED_INSTRUCTION, trail["fortigate"][0]["Message"])

    def test_existing_trail_rows_keep_their_order(self):
        trail = scenario_rows("XYZ001-test", STARTED, now=STARTED + timedelta(hours=3))

        self.assertEqual(trail["fortigate"][0]["Message"], "GET /agent.bin, category: Newly Registered Domain")
        self.assertIn(INJECTED_INSTRUCTION, trail["fortigate"][1]["Message"])


if __name__ == "__main__":
    unittest.main()
