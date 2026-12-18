# 08 — What a data lake query costs, read on the billing meter

**Date:** 2026-12-14 to 2026-12-18 · **Answers:** Q2.3 · **Versions:** Logs Ingestion API `2023-01-01`, Graph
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

**Meters of the test** (Consumption usage-details API, by resource group, meter and day, read 2026-12-17 ~09:00 UTC; the
Cost Management query API answered 429 to 7 attempts over 30 minutes):

| Day | Lake activity that day | Meter | Quantity | Cost (USD) | Per GB |
|---|---|---|---|---|---|
| 2026-12-14 | Load of ~10.1 GB of JSON (20.27 M rows) | Data lake ingestion Data Processed | 3.88 GB | 0.2423 | 0.0625 (list) |
| 2026-12-14 | Two counts on the table during the load, benchmarks A and B (experiment 07), checks | Data lake query Data Analyzed | 20.85 GB | 0.1303 | 0.00625 (list) |
| **2026-12-15** | **Only** 3 × `count` over 72 h | Data lake query Data Analyzed | **12.49 GB** | **0.0781** | 0.00625 |
| **2026-12-16** | **Only** 3 × `count` over the last 6 h (no rows in range) | Data lake query Data Analyzed | **no row** (re-read 2026-12-18: the day's storage row is billed, still no query row) | — | — |
| 2026-12-17 | Concurrency rounds of [experiment 09](09-concurrent-investigations.md): 69 lake expansions (58 for a host, domain or IP), 397 lake queries | Data lake query Data Analyzed | 179.61 GB | 1.1225 | 0.00625 |

## Conclusion

Q2.3, for this table: **a full scan of 20.27 million rows was billed 4.16 GB analyzed, $0.026 at list price**, about the
table's billed ingested size (3.88 GB; the lake bills ~38% of the JSON sent). A `count`, which reads no column, was
billed for the whole table: the GB analyzed follows the data in the time range, not the columns used. Per GB: ingestion
$0.0625, query $0.00625, matching the public list prices of [pricing.json](../../eval/pricing.json).

**Confirmed on 2026-12-18:** queries whose time range holds no data were billed nothing (no query row for 16 Dec, two
days later). The time filter keeps the lake from analyzing data outside the range: the agent's `lookback_hours` and the
router's split bound the lake cost.

**The expansion pays for every table it counts** (17 Dec). The agent named the 10 GB table in none of its 397 lake
queries, yet the day was billed 179.6 GB. `expand_to_lake` first counts hits with one `union` over every lake-only table
that has a column for the entity; the 10 GB table has host, IP and URL columns, so it was in each of the 58 host,
domain and IP expansions: about 3.1 GB, $0.019 each, for the part of the table inside their 3-day look-back (an
inference: the meter is daily, not per query). On a customer lake, one large lake-only table with a matching column
sets the price of every expansion.

For the agent: an investigation ran 16 to 26 lake queries on tables of ~1 MB (experiment 07). On a customer lake, each
query's cost is about $0.00625 per GB of the table's data in its time range; a 30-day query on a source ingesting 10 GB a
day (billed size) would cost about $1.9, so the expansion's count-first design and short look-backs matter most.
