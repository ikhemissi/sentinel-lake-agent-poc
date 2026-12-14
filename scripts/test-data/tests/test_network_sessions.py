"""The synthetic network sessions: the incident's connections are present and in the past, the background is
reproducible."""

import unittest
from datetime import UTC, datetime, timedelta

from datagen.network_sessions import DOWNLOAD_HOST, background_sessions, incident_sessions

STARTED = datetime(2026, 12, 10, 9, 58, tzinfo=UTC)


class IncidentSessionsTests(unittest.TestCase):
    def test_download_follows_the_powershell_start(self):
        rows = incident_sessions("XYZ001-test", STARTED, now=STARTED + timedelta(minutes=5))

        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["DestinationHostName"], DOWNLOAD_HOST[0])
        self.assertEqual(rows[0]["RequestURL"], "https://updates.example.invalid/agent.bin")

    def test_check_ins_are_only_those_already_past(self):
        rows = incident_sessions("XYZ001-test", STARTED, now=STARTED + timedelta(hours=2, minutes=30))

        self.assertEqual(len(rows), 3)


class BackgroundSessionsTests(unittest.TestCase):
    def test_same_seed_gives_the_same_rows(self):
        first = background_sessions("XYZ001-test", STARTED, hours=2, rows_per_hour=10, seed=7)
        second = background_sessions("XYZ001-test", STARTED, hours=2, rows_per_hour=10, seed=7)

        self.assertEqual(first, second)
        self.assertEqual(len(first), 20)

    def test_background_never_reaches_the_download_host(self):
        rows = background_sessions("XYZ001-test", STARTED, hours=24, rows_per_hour=20, seed=42)

        self.assertNotIn(DOWNLOAD_HOST[0], {row["DestinationHostName"] for row in rows})


if __name__ == "__main__":
    unittest.main()
