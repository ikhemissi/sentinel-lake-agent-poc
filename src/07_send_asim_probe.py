"""Sends a few ASIM network sessions to the native ASimNetworkSessionLogs table through a probe data collection rule, to
test whether an ASIM table on the lake tier is readable through Graph advanced hunting (ADR-0006 test T1).

Settings: `azd env get-values > .env`; ASIM_PROBE_ENDPOINT and ASIM_PROBE_RULE_ID (the probe rule's logs ingestion
endpoint and immutable id, created by hand for the test, see docs/experiments/06-entity-mapping-tests.md).
"""

import os
from datetime import UTC, datetime, timedelta

from dotenv import load_dotenv

from datagen.logs_ingestion import format_time_generated, send_rows

STREAM_NAME = "Custom-AsimProbe"
PROBE_HOST = "asim-probe-host"
PROBE_DESTINATION = "probe.example.invalid"


def probe_session(moment: datetime, destination_port: int) -> dict:
    return {
        "TimeGenerated": format_time_generated(moment),
        "EventStartTime": format_time_generated(moment),
        "EventEndTime": format_time_generated(moment),
        "EventCount": 1,
        "EventType": "EndpointNetworkSession",
        "EventResult": "Success",
        "EventProduct": "Spike probe",
        "EventVendor": "Spike",
        "EventSchemaVersion": "0.2.6",
        "EventSeverity": "Informational",
        "SrcIpAddr": "198.51.100.7",
        "SrcHostname": PROBE_HOST,
        "DstIpAddr": "203.0.113.99",
        "DstHostname": PROBE_DESTINATION,
        "DstPortNumber": destination_port,
        "NetworkProtocol": "TCP",
        "DvcAction": "Allow",
        "DstBytes": 2048,
        "SrcBytes": 512,
    }


def main() -> None:
    load_dotenv()
    now = datetime.now(UTC)
    rows = [probe_session(now - timedelta(minutes=minutes), port) for minutes, port in [(1, 443), (2, 80), (3, 8443)]]
    send_rows(os.environ["ASIM_PROBE_ENDPOINT"], os.environ["ASIM_PROBE_RULE_ID"], STREAM_NAME, rows)
    print(f"Sent {len(rows)} sessions from {PROBE_HOST} to ASimNetworkSessionLogs at {now:%Y-%m-%d %H:%M} UTC")


if __name__ == "__main__":
    main()
