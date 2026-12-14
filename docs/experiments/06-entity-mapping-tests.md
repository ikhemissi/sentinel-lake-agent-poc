# 06 — Entity mapping tests (ADR-0006 T1–T3) and the answer-quality baseline

**Date:** 2026-12-11 to 2026-12-12 · **Answers:** Q2.2 (baseline), ADR-0006 F4–F6 · **Versions:** Log Analytics tables
API `2025-07-01`, data collection rules `2023-03-11`, Graph `runHuntingQuery` v1.0, agent version 13 (experiment 05)

## Goal

Check the three assumptions of [ADR-0006](../adr/ADR-0006-entity-mapping-and-guidance.md) before building on them, and
measure answer quality before any change:

- **T1 (F4):** a native ASIM table can be lake-only and is readable through Graph advanced hunting.
- **T2 (F5):** table and column descriptions can be set on custom tables and are returned by the tables API.
- **T3 (F6):** column-name patterns find the entity columns at least as well as today's fixed list.
- **Baseline:** share of expected facts found per question, graded by code, on the 18 recorded answers of experiment 05.

## Setup

- SIEM workspace of [experiment 00](00-environment.md), data lake on.
- T1: the native table `ASimNetworkSessionLogs` (empty, Analytics plan, 90 days) and a probe data collection rule
  (`dcr-asimprobe-…`, kind Direct, input stream `Custom-AsimProbe`, output `Microsoft-ASimNetworkSessionLogs`), created
  by hand for the test with `az rest`; the deployer holds Monitoring Metrics Publisher on it.
- T2: a probe custom table `DescriptionProbe_CL` (Auxiliary plan), created by hand.
- After the tests, the probe table and the probe rule (with its role assignment) were deleted;
  `ASimNetworkSessionLogs` stays on the lake-only plan (it holds only the 3 probe rows).
- T3 and the baseline: offline, from PRs #4 and #5 (GitHub Copilot cloud agent, reviewed and merged 2026-12-12).

## Steps

1. **T2:** `PUT …/tables/DescriptionProbe_CL` with a table description and two column descriptions; read back with
   `GET` on the table and on the table list (the call the MCP server makes); then `PATCH` new descriptions and read back.
   Also read `SecurityEvent` to see what a Microsoft table returns.
2. **T1:** `PATCH …/tables/ASimNetworkSessionLogs` with `"plan": "Auxiliary"`; create the probe rule; send 3 sessions
   (`archive/send_asim_probe.py`, 10:04 UTC on 2026-12-12); query them every 10 minutes through the router
   (`scripts/checks/check_query_tools.py`, `QUERY_IDENTITY=hunting-test`: Log Analytics API and Graph advanced hunting).
3. **T3:** `PYTHONPATH=services/mcp-server:eval uv run python eval/compare_entity_detection.py` (detector in
   `services/mcp-server/sentinel_tools/entity_columns.py`, 15 real table schemas from the public table reference and the 7 column
   families of our 20 test sources, hand-labelled).
4. **Baseline:** `PYTHONPATH=services/mcp-server:eval uv run python eval/grade_answers.py 20261211T1835Z` (facts in `eval/expected_facts.json`,
   each citing the generator line it comes from).

## Result

**T2: confirmed.** The table and column descriptions set at creation, and changed later with `PATCH`, come back through
both the single-table and the list API. Microsoft tables carry no table description, but their standard columns have
one (`SecurityEvent.EventID`: "The identifier that the provider used to identify the event.").

**T1: confirmed.** `ASimNetworkSessionLogs` switched to `Auxiliary` (lake only, total retention 90
days); the probe rule wrote to it (204); the router routes it to the lake (`table_lake_only`) and Graph advanced hunting
accepts the query. The 3 rows were readable through Graph advanced hunting (app-only, `ThreatHunting.Read.All`) by
10:25 UTC, about 21 minutes after sending (0 rows at 10:15), in 4.7 s; the Log Analytics query API returned 0 rows, as
for every lake-only table (experiment 01):

```text
router: lake (table_lake_only) 2026-12-11 to 2026-12-12
log-analytics-query-api: 0 rows, 255 bytes, 1664 ms
graph-run-hunting-query: 3 rows, 821 bytes, 4686 ms
  ['2026-12-12T10:03:02.67933Z', 'asim-probe-host', '198.51.100.7', 'probe.example.invalid', 443]
```

Today's fixed column list wouldn't find these rows by host: it knows `SrcHostName`, not ASIM's `SrcHostname`.

**T3: patterns find far more than the fixed list, with a few wrong matches**
([report](../../eval/results/entity-detection-T3.md)):

| Tables | Labelled entity columns | Fixed list: found / missed / wrong | Detector: found / missed / wrong |
|---|---|---|---|
| 15 real tables (CommonSecurityLog, SecurityEvent, SigninLogs, 4 ASim tables, …) | 209 | 21 / 188 / 0 | 191 / 18 / 10 |
| 7 column families of our 20 test sources | 23 | 20 / 3 / 0 | 23 / 0 / 0 |

The wrong matches are in `SecurityEvent` (7, e.g. `StorageAccount` and `VirtualAccount` read as users), `OfficeActivity`
(2, relative URLs read as domains) and `W3CIISLog` (1). The same author wrote the rules and the labels on these schemas,
so the scores are an upper bound.

**Baseline answer quality** ([report](../../eval/results/QUALITY-20261211T1835Z.md)), share of expected facts found:

| Question | Median (min–max) | Facts missed | Must-not hits |
|---|---|---|---|
| Q1-reference | 1.00 (1.00–1.00) | — | — |
| Q2-open-incidents | 1.00 (1.00–1.00) | — | — |
| Q3-host-processes | 1.00 (1.00–1.00) | — | — |
| Q4-destination | 1.00 (0.83–1.00) | download URL (1 of 3) | — |
| Q5-user-activity | 0.67 (0.67–1.00) | Windows logon (2 of 3) | says there is no Windows logon (1 of 3) |
| Q6-cross-source | 0.83 (0.83–0.92) | Windows events (3 of 3), email delivery (2 of 3) | — |

## Conclusion

- **T2:** table and column descriptions are a workable place for facts about a table ("4624 = logon"), and the server
  can also read the standard column descriptions of Microsoft tables.
- **T3:** pattern detection can be the main column mapping (ADR-0006 option B); a wrong match costs one count query.
  Excluding a few words (`Storage`, `Virtual`, `Relative`, `Template`) would likely remove most wrong matches (not
  tested); agent overrides
  stay the exception.
- **Baseline:** the agent finds the facts of the Analytics-first questions; what it misses are facts whose meaning
  lives in a table's events (Windows logons and events, email delivery), the gap that descriptions and incident-type
  skills target. The next quality run compares against this baseline.
- **T1:** a native ASIM table can be lake-only and is read through the same Graph path as other lake tables, so
  normalizing sources at ingestion (ASIM) works for lake-only data too. Rows were readable after about 21 minutes here,
  much sooner than the 90–120 minutes of G5 for new tables (the table existed already; one observation).

Not shown: whether an ASIM table's rows ingested at Analytics tier are mirrored and readable in the lake (only the
lake-only plan was tested), and the wording of real customer tables beyond the 15 public schemas.
