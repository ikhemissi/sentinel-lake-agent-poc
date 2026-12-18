"""The stage 2 generator: every source gets rows that match its table's columns, and the XYZ001 trail stays in the past."""

import json
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path

from datagen.security_sources import DOWNLOAD, background_rows, scenario_rows

SOURCES = json.loads((Path(__file__).resolve().parents[3] / "infra" / "security-sources.json").read_text())
STARTED = datetime(2026, 12, 10, 9, 58, tzinfo=UTC)


def column_names(family: str) -> set[str]:
    return {column["name"] for column in SOURCES["families"][family]}


class BackgroundRowsTests(unittest.TestCase):
    def test_every_source_gets_rows_with_exactly_its_table_columns(self):
        for source in SOURCES["sources"]:
            with self.subTest(source=source["key"]):
                rows = background_rows(source, "XYZ001-test", STARTED, hours=1, rows_per_hour=3, seed=1)

                self.assertEqual(len(rows), 3)
                self.assertEqual(set(rows[0]), column_names(source["family"]))


class ScenarioRowsTests(unittest.TestCase):
    def test_trail_rows_match_their_source_columns(self):
        families = {source["key"]: source["family"] for source in SOURCES["sources"]}
        trail = scenario_rows("XYZ001-test", STARTED, now=STARTED + timedelta(hours=3))

        for key, rows in trail.items():
            for row in rows:
                with self.subTest(source=key):
                    self.assertEqual(set(row), column_names(families[key]))

    def test_alert_after_now_is_not_sent(self):
        trail = scenario_rows("XYZ001-test", STARTED, now=STARTED + timedelta(minutes=30))

        self.assertEqual(trail["darktrace"], [])
        xyz001_lookups = [row for row in trail["infoblox"] if row["QueryName"] == DOWNLOAD["host"]]
        self.assertEqual(len(xyz001_lookups), 1)


if __name__ == "__main__":
    unittest.main()
