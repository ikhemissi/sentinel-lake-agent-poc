# 07 — Table descriptions and incident-type skills against the quality baseline

**Date:** 2026-12-14 · **Answers:** Q2.2 · **Versions:** agent versions 13 (benchmark A) and 14 (benchmark B), MCP
server at `87fb7f5`, Microsoft Agent Framework 1.27 skills (`SkillsProvider`), gpt-6-luna (Data Zone Standard, 50k
tokens per minute), Log Analytics tables API `2025-07-01`

## Goal

Measure, one change at a time, whether the design of [ADR-0006](../adr/ADR-0006-entity-mapping-and-guidance.md) closes
the gaps of the baseline ([experiment 06](06-entity-mapping-tests.md)): the Windows logon of Q5 and the Windows events
and email delivery of Q6.

- **A, server only:** entity columns detected from each table's schema; table and column descriptions read from the
  workspace's table metadata and returned with `list_tables`, `run_query` and `expand_to_lake`.
- **B, A + agent skills:** two text-only skills, `malicious-execution` and `account-activity`
  ([services/agent/skills](../../services/agent/skills)), and shorter instructions that tell the model to load a matching skill first.

## Setup

- Descriptions on our 23 test tables, set by Terraform (`infra/modules/custom-log-table`, `infra/security-sources.json`):
  generic source documentation (e.g. Windows event IDs and logon types, the email gateway's verdict and action), not
  the benchmark's answers. `azd provision`: 23 tables changed, nothing else; the next preview showed no changes.
- **Fresh test data:** the data of experiment 06 was 4 days old and outside the questions' "last 3 days". Scenario
  `XYZ001-89129dcf` was loaded at 08:44 UTC (`scripts/test-data/load_scenario.py`, then `load_network_sessions.py` and `load_security_sources.py` at 08:50); lake rows
  were readable about 8–14 minutes later. Benchmarks A and B ran on the same data.
- Skills: `SkillsProvider.from_paths(services/agent/skills, script_extensions=(), disable_load_skill_approval=True,
  disable_read_skill_resource_approval=True)`; without the two flags, loading a skill asks for an approval that a hosted
  agent can't give (G37).

## Steps

1. Deploy the server (A), run the benchmark (6 questions × 3, `20261214T0858Z`), grade (`eval/grade_answers.py`), report
   (`eval/build_report.py`).
2. Deploy the agent with skills (version 14), run the benchmark on the same data (`20261214T0946Z`), grade, report.
3. Count `execute_tool load_skill` spans per run in the telemetry.

## Result

**Share of expected facts found, median (min–max)** ([A](../../eval/results/QUALITY-20261214T0858Z.md),
[B](../../eval/results/QUALITY-20261214T0946Z.md), baseline [06](../../eval/results/QUALITY-20261211T1835Z.md)):

| Question | Baseline (exp. 05 agent) | A: descriptions | B: descriptions + skills | Missed in B |
|---|---|---|---|---|
| Q1-reference | 1.00 | 1.00 | 1.00 | — |
| Q2-open-incidents | 1.00 | 1.00 | 1.00 | — |
| Q3-host-processes | 1.00 | 1.00 | 1.00 | — |
| Q4-destination | 1.00 (0.83–1.00) | 0.83 | 0.83 | check-in (3 of 3, data: see below) |
| Q5-user-activity | 0.67 (0.67–1.00) | 0.67 (Windows logon missed 3 of 3) | **1.00 (1.00–1.00)** | — |
| Q6-cross-source | 0.83 (0.83–0.92) | 0.83 (email delivery 3 of 3, Windows events 2 of 3) | **1.00 (1.00–1.00)** | — |

No must-not hits in B (A: once "no Windows logon" in Q5). The Q4 check-in miss in A and B comes from the test data: the
generator writes only the check-ins whose hour has passed at load time (`scripts/test-data/datagen/network_sessions.py:75`), and this
data was loaded 6 minutes after its incident, so it holds none. It isn't an agent error.

**Cost and time, median** ([A](../../eval/results/REPORT-20261214T0858Z.md),
[B](../../eval/results/REPORT-20261214T0946Z.md)):

| Question | End to end (s) A → B | Model calls A → B | Lake queries A → B | Model cost (USD) A → B |
|---|---|---|---|---|
| Q1-reference | 149 → 221 | 7 → 14 | 18 → 21 | 0.0043 → 0.0049 |
| Q2-open-incidents | 37 → 33 | 7 → 7 | 0 → 0 | 0.0023 → 0.0017 |
| Q3-host-processes | 114 → 84 | 9 → 8 | 16 → 6 | 0.0034 → 0.0022 |
| Q4-destination | 128 → 78 | 7 → 6 | 16 → 6 | 0.0034 → 0.0020 |
| Q5-user-activity | 132 → 93 | 9 → 8 | 22 → 2 | 0.0064 → 0.0037 |
| Q6-cross-source | 210 → 226 | 8 → 8 | 27 → 26 | 0.0099 → 0.0084 |

**Skill loads (B):** 15 of 18 runs loaded at least one skill: every run of Q1, Q3, Q5 and Q6, 2 of 3 of Q4, 1 of 3 of
Q2; Q6 loaded 5 times in 3 runs. Which skill was loaded isn't recorded (tool arguments are left out of the telemetry).

**Expansion with detected columns (A):** lake queries in Q6 rose to 27 (17 in experiment 05): the detector matches more
columns and tables, including the ASIM table of experiment 06.

## Conclusion

Q2.2, for this test data: **descriptions alone didn't change the answers; descriptions with incident-type skills found
every expected fact in Q5 and Q6, in all runs**. The skills also made most investigations cheaper and faster: the
account-activity playbook sends the model to the Windows events first (Q5: 2 lake queries instead of 22, 93 s instead of
132 s); the reference question became slower (221 s) because its playbook checks more sources. Model cost stays under
$0.01 per investigation at list price.

What this does not show: the facts and the skills were written by the same team that knows the test scenario, so the
gain is an upper bound; two playbooks cover two incident types; 3 runs per question; one data set. A fairer test uses
questions and data the playbooks weren't written against.
