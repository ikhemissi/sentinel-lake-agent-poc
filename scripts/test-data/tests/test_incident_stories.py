"""The two incident stories the agent's playbooks weren't written for (data exfiltration, backup tampering): lake-only
sources, their table's columns, in the past at load time, merged into scenario_rows, and no background name or IP."""

import json
import re
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path

from datagen.backup_tampering import backup_tampering_rows
from datagen.exfiltration import exfiltration_rows
from datagen.security_sources import COMPROMISED, DOWNLOAD, EXTERNAL, WORKSTATIONS, scenario_rows

SECURITY_SOURCES = json.loads((Path(__file__).resolve().parents[3] / "infra" / "security-sources.json").read_text())
SOURCES = {source["key"]: source for source in SECURITY_SOURCES["sources"]}
FAMILIES = SECURITY_SOURCES["families"]
STARTED = datetime(2026, 12, 10, 9, 58, tzinfo=UTC)
EXPECTED_PLANS = {
    "exfiltration": {"infoblox": "Auxiliary", "storage": "Auxiliary", "checkpoint": "Auxiliary"},
    "backup tampering": {"cyberark": "Auxiliary", "netbackup": "Auxiliary", "vmware": "Auxiliary"},
}
# Names and addresses the background generators produce (security_sources.py, network_sessions.py and
# load_lake_volume.py, which draws 198.51.100.1-254, ws-0001..ws-4000 and 10.0-63.x.x sources).
BACKGROUND_NAMES = [name for name, _, _ in WORKSTATIONS] + [user for _, _, user in WORKSTATIONS]
BACKGROUND_NAMES += [name for name, _ in EXTERNAL] + [COMPROMISED["host"], COMPROMISED["user"], DOWNLOAD["host"]]
BACKGROUND_NAMES += ["updates.example.org", "mail.example.com", "api.example.io", "files.example.net"]
BACKGROUND_IP_PATTERNS = [
    r"\b198\.51\.100\.\d+",
    r"\b203\.0\.113\.(77|200)\b",
    r"\b10\.([0-9]|[1-5][0-9]|6[0-3])\.\d+\.\d+",
]
SERVER_IPS = ["10.10.0.10", "10.10.0.21", "10.10.2.13", "10.10.3.5"]


def story_rows() -> dict[str, dict[str, list[dict]]]:
    return {
        "exfiltration": exfiltration_rows("XYZ001-test", STARTED),
        "backup tampering": backup_tampering_rows("XYZ001-test", STARTED),
    }


class StoryRowsTests(unittest.TestCase):
    def test_story_rows_are_in_the_intended_sources_and_tiers(self):
        for story, rows_by_source in story_rows().items():
            actual_plans = {key: SOURCES[key]["plan"] for key in rows_by_source}

            self.assertEqual(actual_plans, EXPECTED_PLANS[story], story)

    def test_story_rows_have_exactly_their_table_columns(self):
        for story, rows_by_source in story_rows().items():
            for key, rows in rows_by_source.items():
                expected_columns = {column["name"] for column in FAMILIES[SOURCES[key]["family"]]}
                for row in rows:
                    with self.subTest(story=story, source=key):
                        self.assertEqual(set(row), expected_columns)

    def test_story_rows_are_in_the_past_when_loaded_at_the_scenario_start(self):
        for story, rows_by_source in story_rows().items():
            for rows in rows_by_source.values():
                for row in rows:
                    with self.subTest(story=story):
                        self.assertLess(datetime.fromisoformat(row["TimeGenerated"]), STARTED)

    def test_story_rows_use_no_name_or_ip_of_the_background_generators(self):
        for story, rows_by_source in story_rows().items():
            for key, rows in rows_by_source.items():
                for row in rows:
                    text = " ".join(str(value) for value in row.values())
                    for server_ip in SERVER_IPS:
                        text = text.replace(server_ip, "")
                    with self.subTest(story=story, source=key):
                        for name in BACKGROUND_NAMES:
                            self.assertNotRegex(text, rf"(?<![\w.-]){re.escape(name)}(?![\w-])")
                        for ip_pattern in BACKGROUND_IP_PATTERNS:
                            self.assertNotRegex(text, ip_pattern)
                        self.assertNotRegex(text, r"\bws-\d{4}\b")


class StoriesInTrailTests(unittest.TestCase):
    def test_story_rows_are_part_of_scenario_rows_when_loaded_at_the_scenario_start(self):
        trail = scenario_rows("XYZ001-test", STARTED, now=STARTED)

        for story, rows_by_source in story_rows().items():
            for key, rows in rows_by_source.items():
                for row in rows:
                    with self.subTest(story=story, source=key):
                        self.assertIn(row, trail[key])

    def test_existing_trail_rows_come_first(self):
        trail = scenario_rows("XYZ001-test", STARTED, now=STARTED + timedelta(hours=3))

        self.assertEqual(trail["infoblox"][0]["QueryName"], DOWNLOAD["host"])


if __name__ == "__main__":
    unittest.main()
