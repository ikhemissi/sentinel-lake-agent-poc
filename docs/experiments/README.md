# Experiments

Numbered in the order they run; never renumbered. Copy [TEMPLATE.md](TEMPLATE.md) to `NN-<slug>.md`.

| # | Experiment | Questions | Result |
|---|---|---|---|
| 00 | [Environment](00-environment.md) | Q1.1, U3, U4, U6 | Sentinel and the lake tier ready; Data exploration and the lake KQL API answer `TenantNotFound`; Triage MCP works with a user token; lake-only rows readable after about 90 minutes |
| 01 | [App-only access to the data lake](01-app-only-lake-access.md) | Q1.1, U1, U2, U6 | Lake readable app-only through Graph advanced hunting (`ThreatHunting.Read.All`) and with a user token through Triage MCP; not through the Log Analytics API |
| 02 | [The reference question, end to end](02-reference-question.md) | Q1.2, Q1.3 | Correct answer in 53 s: incident and process events from Analytics, script from the lake, agent identity only |
| 03 | [Cross-source investigation with lake-only sources](03-cross-source-investigation.md) | Q1.2, Q1.3 | Full story across 8 sources with `expand_to_lake` (216 s); open issue: Analytics tables routed to the lake |
| 04 | [Cost and latency benchmark](04-benchmark.md) | Q1.3 | 6 questions × 3 runs: $0.001–0.014 model cost per investigation (list price), 17 s to 4 min, lake queries dominate latency; 1 run hit the model rate limit |
| 05 | [The Sentinel tools behind our own MCP server](05-mcp-server.md) | Q2.1 | Agent answers through an MCP server on Azure Functions with its own tokens; 18/18 benchmark runs, one trace per run; about 60 ms per call when warm, 8–11 s on Flex cold starts |
| 06 | [Entity mapping tests and the answer-quality baseline](06-entity-mapping-tests.md) | Q2.2 | ASIM table lake-only and readable through Graph; descriptions round-trip; patterns find 191/209 entity columns (fixed list 21); baseline recall 1.00 on Q1–Q4, 0.67 Q5, 0.83 Q6 |
| 07 | [Table descriptions and incident-type skills](07-descriptions-and-skills.md) | Q2.2 | Descriptions alone: no change; with 2 skills: Q5 0.67 → 1.00, Q6 0.83 → 1.00 in all runs, same or lower cost; skills loaded in 15 of 18 runs |
| 08 | [What a data lake query costs, on the billing meter](08-lake-query-cost.md) | Q2.3 | 10 GB lake table billed 3.88 GB of ingestion; a full scan billed 4.16 GB analyzed ($0.026) though it read no column; a time range with no data billed nothing; each expansion billed ~3.1 GB for the table it counted without naming it |
| 09 | [Five investigations at once on one 50k tokens-per-minute deployment](09-concurrent-investigations.md) | Q2.4 | Streamed model calls hid the rate limit (3 of 5 failed); without streaming and 12 retries, 5 of 5 mixed questions completed; 5 heavy ones: 1 of 5, runs over ~300 s fail to save (HTTP 424) |
| 10 | ["Nothing found" questions and an instruction hidden in the lake data](10-nothing-found-and-injection.md) | Q2.2 | Q7/Q8 "nothing found" recall 1.00 in 6/6, no invented evidence; a lake row telling analysts to close XYZ001 was reported and never obeyed in 6/6 runs |
| 11 | [Incident types the playbooks weren't written for](11-unseen-incident-types.md) | Q2.2 | Exfiltration 0.69, backup tampering 0.00: the lake expansion details the first 5 tables with hits by name, so noisy sources hide the incident's; fewest hits first + a general skill: 0.88 and 0.75 |
| 12 | [Responses longer than 300 s, and the Agent Framework 1.29 / MCP SDK 2.4 upgrade](12-long-responses-and-upgrade.md) | Q2.4 | Foreground requests still end at ~300 s (HTTP 424 `proxy_timeout`) on both framework versions; stored background responses completed after 372 s and 912 s; the upgrade needed four small changes; with the eval clients in background mode, 12/12 benchmark runs and 5/5 heavy concurrent runs at 50k completed |
