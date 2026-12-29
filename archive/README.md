# Archive: one-off probes of the first experiments

These scripts answered a question once and are kept for the record. They aren't run by the POC, linted or tested, and
may need adjusting to run again (their imports follow the current layout: `PYTHONPATH=services/mcp-server:scripts/test-data:scripts/checks`).
Their last version in the original `src/` folder is at commit `a62f33c`.

| File | Question it answered | Experiment |
|---|---|---|
| [send_lake_probe.py](send_lake_probe.py) | Can rows sent to a lake-only table be read back, and through which API? (table `LakeProbe_CL`) | [00](../docs/experiments/00-environment.md), [01](../docs/experiments/01-app-only-lake-access.md) |
| [triage_app_only.py](triage_app_only.py), [triage_probe.py](triage_probe.py) | Does the Sentinel MCP Triage collection accept an app-only token? (no: 401) | [01](../docs/experiments/01-app-only-lake-access.md) |
| [send_asim_probe.py](send_asim_probe.py) | Is a native ASIM table on the lake tier readable through Graph? (yes) | [06](../docs/experiments/06-entity-mapping-tests.md) |
| [interrupted_response_probe.py](interrupted_response_probe.py) | Is a background response recovered after its session is stopped mid-run? (recovery off: no, stays `in_progress`; on: re-run and completed). Needs the temporary `wait_seconds` tool | [13](../docs/experiments/13-background-recovery.md) |
| [long_response_probe.py](long_response_probe.py) | Does a hosted agent response longer than 300 s complete, in the foreground or as a background response? (foreground no, background yes). Needs a temporary `wait_seconds` tool in the agent | [12](../docs/experiments/12-long-responses-and-upgrade.md) |
| [OLD-src-README.md](OLD-src-README.md) | The README of the former `src/` folder | — |
