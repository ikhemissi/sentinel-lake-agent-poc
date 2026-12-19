# 11 — Incident types the playbooks weren't written for

**Date:** 2026-12-18 (runs), 2026-12-19 (analysis) · **Answers:** Q2.2 · **Versions:** agent version 21 (no-streaming
model calls, two skills: malicious-execution, account-activity), gpt-6-luna `2026-09-22` (50k tokens per minute), MCP
server at `114678c`, test data at `dcd386e`

## Goal

Every earlier benchmark question was written together with the agent's playbooks, so recall 1.00 was an upper bound
(experiment 07). Measure recall on two incident types neither playbook covers. Confirmed robust if Q9 and Q10 reach
the recall of the other questions; refuted if they drop, and then the cause matters: model, tools or data.

## Setup

- Stories from the cloud-agent PR #11 (issue #10), reviewed and merged on 2026-12-18 (`dcd386e`), lake-only tables only:
  - **Q9, exfiltration** ([exfiltration.py](../../scripts/test-data/datagen/exfiltration.py)): `files01` resolves
    `drop.share-transfer.invalid` (Infoblox), the storage array logs a large sequential read of `finance$`, then four
    allowed HTTPS uploads, 4.15 GB in total (Check Point), 9 to 8 hours before the scenario.
  - **Q10, backup tampering** ([backup_tampering.py](../../scripts/test-data/datagen/backup_tampering.py)):
    `svc-backup-adm` checked out in CyberArk from `adm-ws-007`, the NetBackup policies `DC01_DAILY` and `FILES01_DAILY`
    set inactive on `nbu-master`, SSH and the ESXi Shell enabled on `esx-03`, 8 to 7 hours before the scenario.
  - Each with 8 to 9 expected facts and 3 must-not facts (`eval/expected_facts.json`).
- Full reload at 22:46 UTC (scenario `XYZ001-ce11b32c`); the loader confirmed the story rows (Check Point 4, CyberArk 1,
  Infoblox 1, VMware 2, NetBackup 2, storage 1). Background: about 240 rows per source over 24 h, including routine
  NetBackup jobs ("status 96: unable to allocate media") for `dc01` and `files01`.

## Steps

1. `QUESTION_IDS=Q9-exfiltration,Q10-backup-tampering RUNS_PER_QUESTION=3 eval/run_benchmark.py` at 23:07 UTC.
2. `eval/grade_answers.py 20261218T2307Z`; answers read.
3. The runs' `sentinel.query` spans (table, tier, rows, purpose) read from Application Insights by trace id.

## Result

| Question | Runs | Seconds | Recall, median (min–max) | Missed most | Must-not hits |
|---|---|---|---|---|---|
| Q9 exfiltration | 2/3 (run 2 failed at 304 s) | 166, 183 | 0.69 (0.62–0.75) | storage read (2/2), HTTPS allowed (2/2), DNS (1/2) | none |
| Q10 backup tampering | 3/3 | 143–181 | **0.00** (0.00–0.38) | NetBackup policies, ESXi shell, `nbu-master`, `esx-03` (3/3); account, workstation, CyberArk (2/3) | none |

- **Q9:** both completed answers found the destination, the 4.15 GB in four sessions and the firewall; run 1 also the
  DNS lookup. No answer mentioned the storage array's read. The `https-allowed` miss is partly the grading form: run 1
  says "Four sessions were allowed" and "443/TCP" farther apart than the form's 80 characters. Forms were left unchanged
  after reading the answers.
- **Q10:** every answer concluded that the backups failed for a media-allocation error, the background noise named by
  the must-not fact `blames-media-failure`, which didn't match their hedged wording. Run 1 found the CyberArk checkout
  but not what followed. No answer found the policy changes or the ESXi shell.
- **Why, from the spans:** each Q10 run called `expand_to_lake` for `dc01` and `files01`. The count step found hits in
  14 to 15 lake-only tables, but the server returns details for **the first 5 tables in name order**
  (`MAX_TABLES_WITH_DETAILS`, [investigation.py](../../services/mcp-server/sentinel_tools/investigation.py)): Arista,
  Check Point, Cisco Firepower, Cisco IOS, Corvil, all background traffic and syslog. NetBackup, VMware and the storage
  array were counted, never shown. The agent then queried `NetBackupJobs_CL` itself (10 to 100 rows) and saw only
  routine jobs: the tampering rows are logged by `nbu-master` and name the policies (`DC01_DAILY`), so a filter on the
  host names `dc01`/`files01` misses them (an inference: the query text isn't recorded), and the model sees at most 50
  rows.
- Q9 run 2 failed at 304 s with no other run in flight: one heavy lake-only investigation can reach the ~300 s ceiling
  on its own (G43).

## Conclusion

- **Q2.2:** without a matching playbook, recall dropped to 0.69 and 0.00. Earlier scores held for the scenario the
  playbooks were written for, not in general.
- The main cause is in the tools, not only the model: the lake expansion picks the tables it shows by name, so on a busy
  server the noisiest sources crowd out the rare ones that hold the incident. A table's hit count is returned but not
  used to choose.
- Not shown: whether ranking the tables differently, a general playbook for unknown incident types, or both, would
  close the gap (next step).
