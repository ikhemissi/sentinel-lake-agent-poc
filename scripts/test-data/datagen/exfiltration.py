"""Data exfiltration story, an incident type the agent has no playbook for: the file server files01 resolves a new
external name and uploads about 4 GB to it over HTTPS in four allowed sessions, after a large sequential read of a
share. The name, the address and the share are fictitious."""

from datetime import datetime, timedelta

from datagen.logs_ingestion import format_time_generated
from datagen.security_sources import SERVERS

FILE_SERVER = ("files01", dict(SERVERS)["files01"])
UPLOAD_DESTINATION = {"host": "drop.share-transfer.invalid", "ip": "203.0.113.141"}
# Bytes sent per upload session: 4,150,000,000 bytes in total (about 4.15 GB, 3.87 GiB).
UPLOAD_SESSIONS = [
    (timedelta(hours=-8, minutes=-58), 1_100_000_000),
    (timedelta(hours=-8, minutes=-36), 1_050_000_000),
    (timedelta(hours=-8, minutes=-14), 1_020_000_000),
    (timedelta(hours=-7, minutes=-52), 980_000_000),
]


def exfiltration_rows(scenario_id: str, started: datetime) -> dict[str, list[dict]]:
    """Rows per source key, timed 9 to 8 hours before the scenario start, so that they are already in the past when
    the security sources are loaded: the DNS lookup, the read of the share, then the upload sessions."""

    def at(offset: timedelta, **fields) -> dict:
        return {"TimeGenerated": format_time_generated(started + offset), "ScenarioId": scenario_id, **fields}

    host, ip = FILE_SERVER
    return {
        "infoblox": [
            at(
                timedelta(hours=-9),
                Vendor="Infoblox",
                SrcIP=ip,
                SrcHostName=host,
                QueryName=UPLOAD_DESTINATION["host"],
                QueryType="A",
                ResponseCode="NOERROR",
                ResponseIP=UPLOAD_DESTINATION["ip"],
            )
        ],
        "storage": [
            at(
                timedelta(hours=-8, minutes=-59),
                Computer=host,
                HostIP=ip,
                Facility="local7",
                SeverityLevel="warning",
                ProcessName="Array",
                SyslogMessage="Large sequential read on share finance$ (vol_finance) by client files01: 4.2 GB in 70 min",
            )
        ],
        "checkpoint": [at(offset, **upload_session(sent_bytes)) for offset, sent_bytes in UPLOAD_SESSIONS],
    }


def upload_session(sent_bytes: int) -> dict:
    """The columns of one allowed HTTPS upload session from files01, as the Check Point firewall logs it."""
    host, ip = FILE_SERVER
    return {
        "DeviceVendor": "Check Point",
        "DeviceProduct": "Quantum",
        "DeviceAction": "allow",
        "SourceIP": ip,
        "SourceHostName": host,
        "DestinationIP": UPLOAD_DESTINATION["ip"],
        "DestinationHostName": UPLOAD_DESTINATION["host"],
        "DestinationPort": 443,
        "Protocol": "TCP",
        "SentBytes": sent_bytes,
        "ReceivedBytes": 48_210,
        "Message": "POST /upload, category: File Storage and Sharing",
    }
