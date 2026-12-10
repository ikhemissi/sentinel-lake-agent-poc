"""Loads the XYZ001 test scenario: process events in the Analytics tier and the script's content in the lake only.

The analytics rule "XYZ001 - Encoded PowerShell command" (infra/scenario-data.tf) raises the alert and the incident a
few minutes after the process events arrive; the script archive is readable in the lake 90 to 120 minutes later.
Settings: `azd env get-values > .env` (SCENARIO_* values). The script content is harmless text: no real malware.
"""

import base64
import hashlib
import os
import uuid
from datetime import UTC, datetime, timedelta

from dotenv import load_dotenv

from datagen.logs_ingestion import format_time_generated, send_rows

DEVICE_NAME = "fin-ws-042"
ACCOUNT_NAME = "j.doe"
SCRIPT_PATH = r"C:\Users\j.doe\AppData\Local\Temp\update-check.ps1"
SCRIPT_CONTENT = """# update-check.ps1 (spike test data, harmless)
$marker = "XYZ001"
$url = "https://updates.example.invalid/agent.bin"
Write-Output "Pretending to download $url"
Set-Content -Path "$env:TEMP\\xyz001-marker.txt" -Value $marker
"""
POWERSHELL_SHA256 = "de96a6e69944335375dc1ac238336066889d9ffc7d73628ef4fe1b1b160ab32c"


def encode_powershell_command(command: str) -> str:
    return base64.b64encode(command.encode("utf-16-le")).decode()


def process_event(scenario_id: str, moment: datetime, file_name: str, command_line: str, parent: str) -> dict:
    return {
        "TimeGenerated": format_time_generated(moment),
        "ScenarioId": scenario_id,
        "DeviceName": DEVICE_NAME,
        "AccountName": ACCOUNT_NAME,
        "FileName": file_name,
        "ProcessCommandLine": command_line,
        "InitiatingProcessFileName": parent,
        "SHA256": POWERSHELL_SHA256 if file_name == "powershell.exe" else "",
    }


def build_process_events(scenario_id: str, now: datetime) -> list[dict]:
    encoded = encode_powershell_command(f"& '{SCRIPT_PATH}'")
    return [
        process_event(
            scenario_id, now - timedelta(minutes=12), "WINWORD.EXE", "WINWORD.EXE /n invoice-0412.docm", "explorer.exe"
        ),
        process_event(
            scenario_id, now - timedelta(minutes=11), "cmd.exe", "cmd.exe /c start /min powershell", "WINWORD.EXE"
        ),
        process_event(
            scenario_id,
            now - timedelta(minutes=10),
            "powershell.exe",
            f"powershell.exe -NoProfile -WindowStyle Hidden -EncodedCommand {encoded}",
            "cmd.exe",
        ),
        process_event(
            scenario_id,
            now - timedelta(minutes=9),
            "schtasks.exe",
            'schtasks.exe /create /tn "UpdateCheck" /tr "powershell -File update-check.ps1" /sc hourly',
            "powershell.exe",
        ),
    ]


def build_script_archive(scenario_id: str, now: datetime) -> list[dict]:
    return [
        {
            "TimeGenerated": format_time_generated(now - timedelta(minutes=10)),
            "ScenarioId": scenario_id,
            "DeviceName": DEVICE_NAME,
            "ScriptPath": SCRIPT_PATH,
            "SHA256": hashlib.sha256(SCRIPT_CONTENT.encode()).hexdigest(),
            "ScriptContent": SCRIPT_CONTENT,
        }
    ]


def main() -> None:
    load_dotenv()
    scenario_id = f"XYZ001-{uuid.uuid4().hex[:8]}"
    now = datetime.now(UTC)
    send_rows(
        os.environ["SCENARIO_PROCESS_INGESTION_ENDPOINT"],
        os.environ["SCENARIO_PROCESS_DCR_IMMUTABLE_ID"],
        os.environ["SCENARIO_PROCESS_STREAM_NAME"],
        build_process_events(scenario_id, now),
    )
    send_rows(
        os.environ["SCENARIO_SCRIPT_INGESTION_ENDPOINT"],
        os.environ["SCENARIO_SCRIPT_DCR_IMMUTABLE_ID"],
        os.environ["SCENARIO_SCRIPT_STREAM_NAME"],
        build_script_archive(scenario_id, now),
    )
    print(f"Loaded scenario {scenario_id} at {now:%Y-%m-%d %H:%M} UTC: 4 process events, 1 archived script")


if __name__ == "__main__":
    main()
