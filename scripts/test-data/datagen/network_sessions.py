"""Synthetic firewall and network sessions (CommonSecurityLog column names) for the XYZ001 scenario: the compromised
workstation's connection to the download host, around a background of ordinary traffic and a few denied connections.
Deterministic for a given seed, so a run can be reproduced. Hosts, addresses and URLs are fictitious."""

import random
from datetime import datetime, timedelta

from datagen.logs_ingestion import format_time_generated

COMPROMISED_HOST = ("fin-ws-042", "10.20.4.42")
DOWNLOAD_HOST = ("updates.example.invalid", "203.0.113.77")
WORKSTATIONS = [
    ("fin-ws-017", "10.20.4.17"),
    ("hr-ws-008", "10.20.6.8"),
    ("dev-ws-031", "10.20.9.31"),
    COMPROMISED_HOST,
]
SERVERS = [("dc01.corp.example", "10.10.0.10", 389, "TCP"), ("files01.corp.example", "10.10.0.21", 445, "TCP")]
INTERNET = [
    ("login.example.com", "198.51.100.10", 443),
    ("cdn.example.net", "198.51.100.45", 443),
    ("mail.example.org", "198.51.100.80", 443),
]
FIREWALLS = [("Fortinet", "FortiGate"), ("Palo Alto Networks", "PAN-OS"), ("Check Point", "VPN-1 & FireWall-1")]


def session(scenario_id: str, moment: datetime, source: tuple, destination: tuple, port: int, **fields) -> dict:
    vendor, product = fields.pop("firewall", FIREWALLS[0])
    row = {
        "TimeGenerated": format_time_generated(moment),
        "ScenarioId": scenario_id,
        "DeviceVendor": vendor,
        "DeviceProduct": product,
        "Activity": "traffic",
        "DeviceAction": "allow",
        "SourceHostName": source[0],
        "SourceIP": source[1],
        "DestinationHostName": destination[0],
        "DestinationIP": destination[1],
        "DestinationPort": port,
        "Protocol": "TCP",
        "RequestURL": "",
        "SentBytes": 1200,
        "ReceivedBytes": 4800,
    }
    row.update(fields)
    return row


def incident_sessions(scenario_id: str, powershell_started: datetime, now: datetime) -> list[dict]:
    """The script's download (allowed, large), then its hourly check-ins via the scheduled task (allowed, small), up
    to now: rows can't be sent in the future."""
    download = session(
        scenario_id,
        powershell_started + timedelta(seconds=4),
        COMPROMISED_HOST,
        DOWNLOAD_HOST,
        443,
        RequestURL="https://updates.example.invalid/agent.bin",
        SentBytes=2310,
        ReceivedBytes=1843200,
    )
    check_ins = [
        session(
            scenario_id,
            powershell_started + timedelta(hours=hour, minutes=1),
            COMPROMISED_HOST,
            DOWNLOAD_HOST,
            443,
            RequestURL="https://updates.example.invalid/check",
            SentBytes=640,
            ReceivedBytes=310,
        )
        for hour in range(1, 4)
        if powershell_started + timedelta(hours=hour, minutes=1) <= now
    ]
    return [download, *check_ins]


def background_sessions(scenario_id: str, end: datetime, hours: int, rows_per_hour: int, seed: int) -> list[dict]:
    generator = random.Random(seed)
    rows = []
    for hour in range(hours):
        for _ in range(rows_per_hour):
            moment = end - timedelta(hours=hour, seconds=generator.randint(0, 3599))
            source = generator.choice(WORKSTATIONS)
            rows.append(ordinary_session(scenario_id, moment, source, generator))
    return rows


def ordinary_session(scenario_id: str, moment: datetime, source: tuple, generator: random.Random) -> dict:
    firewall = generator.choice(FIREWALLS)
    if generator.random() < 0.3:
        name, address, port, protocol = generator.choice(SERVERS)
        return session(scenario_id, moment, source, (name, address), port, Protocol=protocol, firewall=firewall)
    name, address, port = generator.choice(INTERNET)
    denied = generator.random() < 0.05
    return session(
        scenario_id,
        moment,
        source,
        (name, address),
        port,
        firewall=firewall,
        DeviceAction="deny" if denied else "allow",
        SentBytes=generator.randint(300, 9000),
        ReceivedBytes=0 if denied else generator.randint(1000, 250000),
    )
