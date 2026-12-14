# 04 — Cost and latency benchmark

**Date:** 2026-12-11 · **Versions:** as [03](03-cross-source-investigation.md) run 5 (router split, telemetry at ratio 1.0); model gpt-6-luna 2026-09-22, Data Zone Standard, 50k tokens per minute

## Goal

[Q1.3](../QUESTIONS.md), PRD O3: what an investigation costs and how long it takes, per step and end to end, over
representative questions run several times.

## Setup

- 6 questions ([questions.json](../../eval/questions.json)) from Analytics-only to full cross-source, each run 3 times,
  one after the other, 10:03 to 11:05 UTC, against the deployed agent, with the XYZ001 data of experiments 02 and 03.
- Each run gets its own trace ID; [build_report.py](../../eval/build_report.py) reads its spans: model calls and tokens,
  queries per tier with rows, bytes and latency.
- Prices: public list prices from the Azure Retail Prices API, France Central, no discount ([pricing.json](../../eval/pricing.json)):
  input $0.12, cached input $0.012, output $0.60 per 1M tokens; lake queries $0.00625 per GB analyzed; Analytics
  queries no per-query charge.

## Result

Median (min–max) over 3 runs ([REPORT](../../eval/results/REPORT-20261211T1003Z.md), [per-run CSV](../../eval/results/metrics-20261211T1003Z.csv)):

| Question | End to end (s) | Model calls | Input tokens | Analytics queries | Lake queries | Lake query time (s) | Model cost (USD) |
|---|---|---|---|---|---|---|---|
| Q1 reference (Analytics + lake) | 116 (116–134) | 9 | 41,138 | 4 | 18 | 92 | 0.0036 |
| Q2 open incidents (Analytics) | 34 (17–48) | 7 | 27,725 | 5 | 0 | 0 | 0.0023 |
| Q3 host processes (Analytics) | 79 (55–101) | 8 | 32,221 | 7 | 6 | 26 | 0.0033 |
| Q4 destination (lake) | 96 (62–99) | 7 | 23,893 | 4 | 14 | 84 | 0.0026 |
| Q5 user activity (lake expansion) | 172 (168–176), 2 runs | 8 | 78,518 | 10 | 29 | 179 | 0.0074 |
| Q6 cross-source | 224 (172–233) | 10 | 157,568 | 16 | 18 | 94 | 0.0104 |

- **Cost:** model cost is **$0.001 to $0.014 per investigation** at list price; all 18 runs together cost $0.079.
  Lake query cost is at most $0.002 for all runs (bound: every lake query counted as scanning all ~1 MB of test lake
  data). For a customer, the lake cost is *lake queries × GB analyzed × $0.00625*; with production volumes, GB
  analyzed per query, not the model, may dominate. It isn't reported per query (G11) and must be measured on their data.
- **Latency:** lake queries dominate. They take 3 to 10 s each; Analytics queries about 0.5 s. Questions that touch the
  lake take 1.5 to 4 minutes; the Analytics-only question 17 to 48 s.
- **Variance:** the same question can take twice as long from one run to the next (Q3: 55 to 101 s), as the model chooses
  different queries (Q3: 6 to 16 lake queries for an Analytics question: it sometimes chose to look in the lake too).
- **Failure (1 of 18):** Q5 run 3 hit the model deployment's **token rate limit** (50k per minute) after 87 tool
  queries (66 on the lake) and 104k input tokens: the agent kept searching. No run limit or retry stopped it.
- **Token counts:** the agent endpoint's `usage` reports **3.0 times** the input tokens of the model spans (2.84M vs
  0.95M for the completed runs). The Foundry account's `InputTokens` metric for the same window, 1,056,484, equals the
  spans' total including the failed run exactly: **the spans are what the model counted**; costs above use them.

## Fix and rerun (2026-12-11, 11:19 UTC)

The agent now bounds every run: at most **30 tool calls** and **300 s** of tool loop (Agent Framework
`max_function_calls`, `max_duration_seconds`; when reached, the model must answer with what it has), and the model
client retries a rate-limited call **6 times** instead of the SDK's default 2, honouring `Retry-After`
([investigator.py](../../services/agent/investigator.py)).

Q5 rerun 3 times ([REPORT](../../eval/results/REPORT-20261211T1119Z.md)): **3 of 3 completed**, median **55 s** (46–135),
2 lake queries (2–27), 14,926 input tokens, **$0.0025** (before: 172 s, 29 lake queries, $0.0074, 1 failure in 3).

**Answer quality gap:** all three runs found the Cisco ISE 802.1X login (lake) but **missed the Windows logon** (event
4624 for `j.doe` in `WindowsSecurityEvents_CL`, Analytics tier). `expand_to_lake` covers only lake-only tables, and the
model didn't search the Analytics tables for the user. A quality evaluation (expected facts per question) would catch
this; the benchmark measures cost and latency only.

## Conclusion

An investigation costs cents in model tokens at list price; its time is mostly lake queries, then model turns. Bounding
each run (30 tool calls, 300 s) and retrying the model's rate limit made Q5 reliable and three times faster. Still to do
for a customer: measure GB analyzed per lake query on their volumes, and add a quality evaluation with expected facts.
