"""Backup tampering story, an incident type the agent has no playbook for: the admin account svc-backup-adm is checked
out in CyberArk, then the NetBackup policies of dc01 and files01 are set inactive and SSH and the ESXi Shell are
enabled on esx-03, all from one admin workstation. The account, the workstation and its address are fictitious."""

from datetime import datetime, timedelta

from datagen.logs_ingestion import format_time_generated
from datagen.security_sources import SERVERS

ADMIN = {"user": "svc-backup-adm", "host": "adm-ws-007", "ip": "10.80.1.7"}
BACKUP_SERVER = ("nbu-master", dict(SERVERS)["nbu-master"])
HYPERVISOR = ("esx-03", dict(SERVERS)["esx-03"])


def backup_tampering_rows(scenario_id: str, started: datetime) -> dict[str, list[dict]]:
    """Rows per source key, timed 8 to 7 hours before the scenario start, so that they are already in the past when
    the security sources are loaded: the checkout, the deactivated policies, then SSH and shell on the hypervisor."""

    def at(offset: timedelta, **fields) -> dict:
        return {"TimeGenerated": format_time_generated(started + offset), "ScenarioId": scenario_id, **fields}

    def server_message(offset: timedelta, server: tuple, process: str, message: str) -> dict:
        host, ip = server
        fields = {"Computer": host, "HostIP": ip, "Facility": "local7", "SeverityLevel": "notice"}
        return at(offset, **fields, ProcessName=process, SyslogMessage=message)

    by_admin = f"by {ADMIN['user']} from {ADMIN['ip']}"
    return {
        "cyberark": [
            at(
                timedelta(hours=-8),
                Vendor="CyberArk",
                Product="PAM",
                EventType="Privileged account checkout",
                Result="Success",
                UserName=ADMIN["user"],
                SrcHostName=ADMIN["host"],
                SrcIP=ADMIN["ip"],
                TargetResource="vault:backup-admins",
                Reason="",
            )
        ],
        "netbackup": [
            server_message(
                timedelta(hours=-7, minutes=-52),
                BACKUP_SERVER,
                "NetBackup",
                f"Policy DC01_DAILY set inactive {by_admin} (bpplinfo DC01_DAILY -modify -inactive)",
            ),
            server_message(
                timedelta(hours=-7, minutes=-51),
                BACKUP_SERVER,
                "NetBackup",
                f"Policy FILES01_DAILY set inactive {by_admin} (bpplinfo FILES01_DAILY -modify -inactive)",
            ),
        ],
        "vmware": [
            server_message(timedelta(hours=-7, minutes=-45), HYPERVISOR, "ESXi", f"hostd: SSH enabled {by_admin}"),
            server_message(
                timedelta(hours=-7, minutes=-44), HYPERVISOR, "ESXi", f"hostd: ESXi Shell enabled {by_admin}"
            ),
        ],
    }
