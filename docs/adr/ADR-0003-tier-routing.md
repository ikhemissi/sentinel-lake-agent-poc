# ADR-0003 — A deterministic tier router in code

**Status:** proposed (revised 2026-12-10) · **Date:** 2026-12-08

## Context

The agent must query the Analytics tier first and move to the data lake only when the data is not there or the answer
needs more detail or history. The decision must be explicit, logged and testable, not left to the prompt
([PRD](../PRD.md) O2).

| # | Assumption | Status | Evidence |
|---|---|---|---|
| C1 | Each table has an Analytics retention and a total (lake) retention, up to 12 years; a table can be lake-only, and then analytics rules and hunting stop on it | confirmed | [Table tiers and retention](https://learn.microsoft.com/azure/sentinel/manage-table-tiers-retention) |
| C2 | Data reaches the lake 90 to 120 minutes after it is ingested or after a tier change; only data ingested after onboarding is mirrored | confirmed | [Lake onboarding](https://learn.microsoft.com/azure/sentinel/datalake/sentinel-lake-onboarding) |
| C3 | Lake interactive query limits (30 per minute and 10 concurrent per tenant, 500,000 rows, 64 MB, 4-minute timeout) are documented for lake KQL; the limits of advanced hunting (Graph `runHuntingQuery`, Triage `RunAdvancedHuntingQuery`) over the lake tier are not | confirmed (lake KQL; another page says 8 minutes) / unknown (advanced hunting) | [Lake service limits](https://learn.microsoft.com/azure/sentinel/datalake/sentinel-lake-service-limits), [KQL queries](https://learn.microsoft.com/azure/sentinel/datalake/kql-queries) |
| C4 | Table tiers and retentions can be read from the workspace (tables API): a lake-only table has plan `Auxiliary`; Analytics tables show `retentionInDays` and `totalRetentionInDays` | confirmed | [Experiment 00](../experiments/00-environment.md) steps 11, 19 |

## Decision

A pure-Python `TierRouter` decides the tier for each query the agent wants to run. The model proposes *what* to look
for (table, KQL, time range, why); the router decides *where*, in this order:

| Rule | Condition | Tier | Reason code |
|---|---|---|---|
| 1 | The table is lake-only (plan `Auxiliary`) | Lake | `table_lake_only` |
| 2 | The time range starts before the table's Analytics retention: **split** at the boundary, the recent part on Analytics (rules 3 and 4), the older part on the lake. A range entirely older than the retention goes to the lake | Analytics + lake | `outside_analytics_retention` for the lake part |
| 3 | The whole time range is newer than the mirroring delay (it starts less than the delay ago, C2) | Analytics | `too_recent_for_lake` |
| 4 | Default | Analytics | `analytics_first` |
| ~~5~~ | ~~After an Analytics result with zero rows or empty detail columns, rerun in the lake~~ | — | removed 2026-12-10, see below |

- The table catalogue (tier, retention per table) is loaded from the workspace at start-up (C4), or from a file in tests.
- Each decision is a `RouteDecision(tier, reason, table, time_range)`, logged and added to the tool-call span
  (`route.tier`, `route.reason`), so the benchmark counts calls per tier and why.
- The router is unit-tested on every rule and on their order, with no Azure call.
- Lake queries go through a small limiter that respects C3 (no retry storm when the lake rejects a request); the real
  limits of advanced hunting over the lake are measured in the benchmark.

Revision 2026-12-10: rule 3 first tested the *end* of the range. The agent's queries always end now, so every query
was "too recent" and rule 5 could never escalate; found by the unit tests of the investigation tools.

### Revision 2026-12-10: two kinds of "go to the lake"

Experiment 03 showed that rule 5 only reran the **same** table in the lake. Within the Analytics retention the lake holds
the same rows (A3 of ADR-0001), so the rerun cost a lake query and found nothing. The value of the lake is elsewhere:
**lake-only sources** (firewalls, DNS, network access, syslog) that the Analytics tier never had.

| Case | Decided by | How |
|---|---|---|
| A. The same table, older than its Analytics retention | Router, rules 1 to 4 | Unchanged; rule 5 removed |
| B. Other, lake-only tables about the same entity | The model decides **when** (with a logged reason); code decides **where and how much** | Tool `expand_to_lake(entity_type, value, lookback_hours, reason)`: the catalogue's columns select every lake-only table that can mention a host, IP, user or domain; **one** union query counts hits per table; details only for tables with hits (at most 5 tables, 20 rows each). Values are restricted to plain identifiers before reaching KQL. Reason code `lake_only_source` |

"Lake only when needed" (PRD O2) therefore means: needed when the Analytics evidence doesn't cover the period (case A)
or the entity's activity (case B).

### Revision 2026-12-11: split instead of "whole query to the lake"

Rule 2 sent a whole query to the lake as soon as its range started before the retention, so a 120-day question about a
recent incident read recent rows from the lake too (slower, billed per query). Now `TierRouter.plan` returns one or two
parts; `run_query` runs both, tags each row with its tier (`_tier`) and returns per-part row counts and latencies.
Limit: `summarize`, `take` and `top` run once per part, so their rows are per tier, not totals; the answer says so.

## Why hard to reverse

The routing rules define what the benchmark measures (calls and cost per tier). Moving the decision into the prompt
later would make it untestable and change every figure of the report.

## Consequences

- The model cannot query the lake directly; it can only ask, and the reason is visible.
- The rules use the table catalogue, so new tables or retention changes need no code change.
- Case B needs a mapping from entity types to column names (`lake_expansion.ENTITY_COLUMNS`): reviewed per customer schema.

## Alternatives

| Option | Why not |
|---|---|
| Routing in the system prompt | Not testable, not reliably logged; excluded by O2 |
| Always query both tiers | Doubles lake cost and hits the lake limits (C3); the POC must show the saving |
| A second LLM call to choose the tier | One more model call per tool call, non-deterministic |
