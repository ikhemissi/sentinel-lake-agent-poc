"""Sends a few rows to the lake-only test table (LakeProbe_CL) through the Logs Ingestion API, as the signed-in user.

Settings come from the azd environment (`azd env get-values > .env`): LAKE_PROBE_INGESTION_ENDPOINT,
LAKE_PROBE_DCR_IMMUTABLE_ID, LAKE_PROBE_STREAM_NAME. Prints the probe id to look for in the lake 90 to 120 minutes later.
"""

import json
import os
import urllib.request
import uuid
from datetime import UTC, datetime

from azure.identity import AzureCliCredential
from dotenv import load_dotenv

INGESTION_SCOPE = "https://monitor.azure.com/.default"
ROW_COUNT = 5


def build_rows(probe_id: str) -> list[dict]:
    # The lake tier accepts TimeGenerated only in ISO 8601 with microseconds.
    sent_at = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
    return [
        {"TimeGenerated": sent_at, "ProbeId": probe_id, "Message": f"lake probe row {row_number}"}
        for row_number in range(1, ROW_COUNT + 1)
    ]


def send_rows(rows: list[dict]) -> int:
    endpoint = os.environ["LAKE_PROBE_INGESTION_ENDPOINT"].rstrip("/")
    rule_id = os.environ["LAKE_PROBE_DCR_IMMUTABLE_ID"]
    stream = os.environ["LAKE_PROBE_STREAM_NAME"]
    url = f"{endpoint}/dataCollectionRules/{rule_id}/streams/{stream}?api-version=2023-01-01"

    token = AzureCliCredential().get_token(INGESTION_SCOPE).token
    request = urllib.request.Request(
        url,
        data=json.dumps(rows).encode(),
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=60) as response:
        return response.status


def main() -> None:
    load_dotenv()
    probe_id = str(uuid.uuid4())
    status = send_rows(build_rows(probe_id))
    print(f"HTTP {status}: sent {ROW_COUNT} rows with ProbeId {probe_id} at {datetime.now(UTC):%Y-%m-%d %H:%M} UTC")


if __name__ == "__main__":
    main()
