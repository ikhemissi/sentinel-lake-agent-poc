"""Loads stage 2 lake data: 24 hours of background events into every security source of infra/security-sources.json,
and the XYZ001 trail (email, Windows events, network access, DNS, firewall, Darktrace) for the latest scenario
already loaded (scripts/test-data/load_scenario.py). New tables are queryable 90 to 120 minutes after their first rows.
Settings: `azd env get-values > .env` (SECURITY_SOURCES_INGESTION, SENTINEL_WORKSPACE_CUSTOMER_ID). TRAIL_ONLY=1 with
TRAIL_SINCE=<ISO time of the last run> sends only the incident rows timed after it (e.g. the later Darktrace alert)."""

import json
import os
from datetime import UTC, datetime
from pathlib import Path

from dotenv import load_dotenv

from datagen.logs_ingestion import send_rows
from datagen.scenario import latest_scenario
from datagen.security_sources import background_rows, scenario_rows

SOURCES_FILE = Path(__file__).resolve().parents[2] / "infra" / "security-sources.json"
BACKGROUND_HOURS = 24
BACKGROUND_ROWS_PER_HOUR = 10
# The Logs Ingestion API accepts at most 1 MB per call: send in batches.
BATCH_SIZE = 500


def main() -> None:
    load_dotenv()
    sources = json.loads(SOURCES_FILE.read_text())["sources"]
    ingestion = json.loads(os.environ["SECURITY_SOURCES_INGESTION"])
    scenario_id, started = latest_scenario(os.environ["SENTINEL_WORKSPACE_CUSTOMER_ID"])
    now = datetime.now(UTC)
    trail = scenario_rows(scenario_id, started, now)

    total = 0
    for source in sources:
        rows = trail.get(source["key"], [])
        if os.environ.get("TRAIL_ONLY") == "1":
            rows = [row for row in rows if row["TimeGenerated"] >= os.environ["TRAIL_SINCE"]]
        else:
            rows = rows + background_rows(source, scenario_id, now, BACKGROUND_HOURS, BACKGROUND_ROWS_PER_HOUR, seed=42)
        if not rows:
            continue
        target = ingestion[source["key"]]
        for first in range(0, len(rows), BATCH_SIZE):
            send_rows(target["endpoint"], target["rule_id"], target["stream"], rows[first : first + BATCH_SIZE])
        total += len(rows)
        print(f"{source['table']}: {len(rows)} rows ({len(trail.get(source['key'], []))} from the incident)")
    print(f"Loaded {total} rows into {len(sources)} sources for {scenario_id} at {now:%H:%M} UTC")


if __name__ == "__main__":
    main()
