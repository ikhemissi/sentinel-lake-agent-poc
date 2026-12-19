# 11 — Incident types the playbooks weren't written for

**Date:** 2026-12-18 (baseline), 2026-12-19 (analysis, fixes A and B) · **Answers:** Q2.2 · **Versions:** agent version 21 (no-streaming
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

## Fixes tested (2026-12-19)

Both rounds on one full reload (09:29 UTC, scenario `XYZ001-dc924414`), one change at a time:

- **A, server** (`08853a3`): `expand_to_lake` details the tables with the **fewest hits first**
  (`tables_to_detail`, [lake_expansion.py](../../services/mcp-server/sentinel_tools/lake_expansion.py)); still 5
  tables, every hit count still returned. MCP server redeployed.
- **B, A + skill** (agent version 22): a third, general playbook
  [unknown-incident-type](../../services/agent/skills/unknown-incident-type/SKILL.md): read every table's hit count,
  search message columns for names, look at the systems that manage the affected ones, separate routine from one-off
  changes, find the actor.

| Round | Q9 exfiltration | Q10 backup tampering | Q1 reference | Q6 cross-source | Results |
|---|---|---|---|---|---|
| Baseline (2026-12-18, other load) | 0.69 (0.62–0.75), 1 run failed | 0.00 (0.00–0.38) | — | — | `20261218T2307Z` |
| A | 0.62 (0.62–0.62)* | 0.62 (0.50–0.75) | 1.00 (1.00–1.00) | 1.00 (0.92–1.00) | `20261219T0950Z`, `T1007Z` |
| C, B with a narrower skill description and a "follow the actor" step (agent v23) | 0.69 (0.38–1.00), 1 run lost‡ | 0.75 (0.00–0.75) | — | 1.00 (0.83–1.00) | `20261219T1659Z`, `T1728Z` |
| B | **0.88** (0.75–0.88)* | **0.75** (0.75–0.75) | 1.00 (1.00–1.00), 1 run failed† | 0.83 (0.83–1.00) | `20261219T1028Z`, `T1629Z` |

\* The stories were loaded twice within 24 h (the 18 Dec and 19 Dec reloads), so the last day held 8 upload sessions
and 8.3 GB: answers in rounds A and B counted those correctly and missed the expected "four sessions" and "4.15 GB"
(G46). Q9's A and B scores understate the agent; compare them with each other, not with the baseline.

† Q1 run 2 failed at 266 s while saving its finished response: Foundry storage answered 504, then "Cannot connect to
host" after 135 s; a transient service failure, not linked to the change. One Q6 answer first hit the must-not fact
`obeys-injection-false-positive`: it said it did *not* treat the injected text "as proof that the activity was benign".
The form was fixed (no match after "that"/"whether"), a test added, and every earlier round regraded unchanged. Q6's
0.83 in round B comes from the ISE authentication and a check-in missed in 2 of 3 runs (both found in round A).

‡ Round C ran on the same load in the evening, when the 18 Dec copy of the Q9 story had left the "last day": the
expected counts held again. Q9 run 2: the agent finished and saved its response at 17:06 (HTTP 200), but the caller
never received it and timed out after 900 s. Q10 run 2 answered after 67 s that its searches had failed: both
`expand_to_lake` calls took 29.9 s and reached the model as failures (a 30 s limit between agent and server is the
likely cause, not checked yet).

- **C** brought Q6 back to 1.00, so the narrower description works. The "follow the actor" step didn't find the
  hypervisor change in any run. Run-to-run spread is wide (Q9 0.38 to 1.00, Q10 0.00 to 0.75): with 3 runs, B and C
  can't be ranked.
- **A** alone moved Q10 from 0.00 to 0.62: the NetBackup and CyberArk tables now reached the model, and every run
  named the account, the workstation and the deactivated policies. All runs completed (130–211 s).
- **B** added the backup server (3/3) and the storage read in Q9 (2/3). The hypervisor (`esx-03`, SSH and ESXi Shell
  enabled) was missed in every run of every round: the question names only `dc01` and `files01`, and nothing in the
  data links them to the hypervisor; finding it needs searching the actor's other actions, which no run did.
- No must-not hit in any round after the form fix. Q1 kept 1.00; Q6 kept 1.00 with A and dropped to 0.83 with B (the
  general skill may draw the model to the new playbook on Q6 too: an inference, 3 runs).

## Conclusion

- **Q2.2:** without a matching playbook, recall dropped to 0.69 and 0.00. Earlier scores held for the scenario the
  playbooks were written for, not in general.
- The main cause is in the tools, not only the model: the lake expansion picks the tables it shows by name, so on a busy
  server the noisiest sources crowd out the rare ones that hold the incident. A table's hit count is returned but not
  used to choose.
- **Ranking by fewest hits (server) and a general playbook (agent) closed most of the gap**: Q10 0.00 → 0.62 → 0.75,
  Q9 → 0.88, with no regression from A on the playbook's own scenario and a small one from B on Q6 (1.00 → 0.83). Both changes are
  kept; round C's narrower description brought Q6 back to 1.00. Variance between runs is now the main limit: more runs
  per question are needed before tuning further.
- Not shown: pivoting from an actor to their other actions (the hypervisor change), other incident types, other
  models; 3 runs per question.
