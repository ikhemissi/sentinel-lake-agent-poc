"""Sends a few rows to the lake-only test table (LakeProbe_CL) through the Logs Ingestion API, as the signed-in user.

Settings come from the azd environment (`azd env get-values > .env`): LAKE_PROBE_INGESTION_ENDPOINT,
LAKE_PROBE_DCR_IMMUTABLE_ID, LAKE_PROBE_STREAM_NAME. Prints the probe id to look for in the lake 90 to 120 minutes later.
"""

import os
import uuid
from datetime import UTC, datetime

from dotenv import load_dotenv

from datagen.logs_ingestion import format_time_generated, send_rows

ROW_COUNT = 5


def build_rows(probe_id: str) -> list[dict]:
    sent_at = format_time_generated(datetime.now(UTC))
    return [
        {"TimeGenerated": sent_at, "ProbeId": probe_id, "Message": f"lake probe row {row_number}"}
        for row_number in range(1, ROW_COUNT + 1)
    ]


def main() -> None:
    load_dotenv()
    probe_id = str(uuid.uuid4())
    send_rows(
        os.environ["LAKE_PROBE_INGESTION_ENDPOINT"],
        os.environ["LAKE_PROBE_DCR_IMMUTABLE_ID"],
        os.environ["LAKE_PROBE_STREAM_NAME"],
        build_rows(probe_id),
    )
    print(f"Sent {ROW_COUNT} rows with ProbeId {probe_id} at {datetime.now(UTC):%Y-%m-%d %H:%M} UTC")


if __name__ == "__main__":
    main()
