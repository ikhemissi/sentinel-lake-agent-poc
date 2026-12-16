# 08 — What a data lake query costs, read on the billing meter

**Date:** 2026-12-14 to 2026-12-17 · **Answers:** Q2.3 · **Versions:** Logs Ingestion API `2023-01-01`, Graph
`runHuntingQuery` v1.0, Cost Management query API `2023-11-01`; public list prices of
[eval/pricing.json](../../eval/pricing.json) (Azure Retail Prices API, francecentral)

## Goal

Measure the GB that the billing meter **"Sentinel · Data lake query Data Analyzed"** counts for a lake query, on a
volume large enough to show, and whether a time filter reduces it. Until now the lake cost was only bounded (every
query counted as scanning all ~1 MB of test data, G11).

## Setup

- A lake-only table `LakeVolumeTraffic_CL` (Auxiliary plan, 30 days) and its ingestion rule
  ([infra/lake-cost.tf](../../infra/lake-cost.tf)), filled with synthetic firewall sessions spread over 47 hours by
  `scripts/test-data/load_lake_volume.py` (gzip, 16 calls in parallel, 1 MB of JSON per call; the ingestion API accepts 1 MB per
  call and 2 GB per minute per rule).
- The meter is **daily**, so each query set runs alone on its UTC day: no agent runs, benchmarks or other lake queries
  that day. Queries run as the test app with the agent's permissions (`scripts/checks/run_lake_cost_queries.py`).

| Day (UTC) | Lake queries that day | Question |
|---|---|---|
| 2026-12-15 | 3 × `LakeVolumeTraffic_CL \| count` over 72 h (`full-scan`) | GB billed per full scan, against the table's size |
| 2026-12-16 | 3 × `… \| where TimeGenerated > ago(6h) \| count` over 6 h (`last-6h`) | Does a time filter cut the GB billed? |

## Steps

1. `azd provision` (3 resources added). Trial loads of 0.01 and 0.2 GB, then the full load.
2. **Load:** the first full load stopped after about 3.2 GB on a network timeout (the loader retried only HTTP errors;
   fixed); a second run sent 6.91 GB more with new batch numbers in 16 minutes. In all about **10.1 GB of JSON, 20.27
   million rows** (`summarize count()` through Graph: 20,269,583 rows from 2026-12-12 12:04 to 2026-12-14 11:15 UTC,
   51 s; 0.03% below the rows sent, the last batches arriving). The new table was queryable through Graph about 20
   minutes after creation; the workspace's `Usage` table recorded none of it.
3. **Day 1 (2026-12-15, 08:07 UTC):** `QUERY_SET=full-scan`, 3 runs, each `[[20269583]]` in 7.2, 8.6 and 7.6 s
   (`eval/results/lake-cost-queries.jsonl`); no other lake query that UTC day (the perimeter, in transition mode, blocks
   nothing).
4. **Day 2 (2026-12-16, 17:04 UTC):** `QUERY_SET=last-6h`, 3 runs, each `[[0]]` in 9.1, 6.0 and 5.3 s: the table's rows
   end on 2026-12-14 11:15 UTC, so the 6-hour window holds none. The meter then shows whether a time filter skips data
   outside its range (about 0 GB billed) or scans the whole table (about the day-1 volume).
5. Meters read on 2026-12-17 by resource group, meter and day.

## Result

**Already visible before the test** (Cost Management, resource group, by day):

| Day | Lake queries that day | "Data lake query Data Analyzed" | Cost (USD) |
|---|---|---|---|
| 2026-12-10 | a few probes on ~0.1 MB | 0.0015 GB | 0.00 |
| 2026-12-11 | 610 benchmark lake queries (metrics of 3 benchmarks) on ~1 MB of lake data | 0.0723 GB | 0.0005 |

_Pending: load volume, day 1 and day 2 meters._

## Conclusion

_Pending._
