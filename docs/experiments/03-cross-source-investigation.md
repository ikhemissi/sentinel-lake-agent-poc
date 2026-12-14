# 03 — Cross-source investigation with lake-only sources

**Date:** 2026-12-10 · **Versions:** as [02](02-reference-question.md); 20 security sources ([security-sources.json](../../infra/security-sources.json)), stage 1 network sessions; Graph v1.0 `runHuntingQuery`

## Goal

Can the agent build an incident story across many sources, most of them **lake only**, with its own identity? Checks
Q1.2 ("lake only when needed") with realistic data, and gives latency figures for Q1.3.

## Setup

| Data (UTC load time) | Tier |
|---|---|
| XYZ001 incident, alerts, process events (10:08) | Analytics |
| Script archive (10:08) | Lake only |
| 482 firewall/network sessions, stage 1 (11:35) | Lake only |
| 20 security sources, 4,807 rows: 24 h of background, plus the XYZ001 trail in email (Analytics), Windows (Analytics), Cisco ISE, Infoblox DNS, FortiGate (lake), Darktrace (Analytics, 13:48) (11:50) | 17 lake only, 3 Analytics |

Question used for runs 2 to 4: *"Investigate incident XYZ001 end to end for host fin-ws-042 and user j.doe: how did it
start, did the script reach the internet and download anything, and is the host still communicating with that
destination? Check every relevant source, including network, DNS, email and security tool logs, and say which tier
each piece of evidence came from."*

## Runs

| # | Time (UTC) | Agent version | Result | End to end |
|---|---|---|---|---|
| 1 | 13:50 | Router rules 1–5, catalogue loaded once per container | Reference question (as in 02): correct, but it didn't look at the network data now in the lake | 17 s |
| 2 | 13:51 | Same | Found the download (1.8 MB) and one check-in in `ScenarioNetworkSessions_CL` (lake). **Missed the 20 new source tables**: the catalogue had been loaded before they existed. Queried empty standard tables (`DnsEvents`, `EmailEvents`, `SecurityEvent`, …) and **rule 5 re-ran each empty Analytics query in the lake** for nothing | 140 s |
| 3 | ~14:00 | Catalogue refreshed every 10 min | Run interrupted; no result recorded | — |
| 4 | 15:47 | **`expand_to_lake`, rule 5 removed** ([ADR-0003](../adr/ADR-0003-tier-routing.md) revision) | **Full story across 8 sources**: phishing email with `invoice-0412.docm` (Secure Email) → Word, cmd, encoded PowerShell, scheduled task → alert and 4 incidents → script → DNS lookup (Infoblox) → firewall download of 1.8 MB (FortiGate, network sessions) → last contact at 10:59 (`/check`). ISE authentication found too. It checked the other lake-only sources and reported no matches. Answered the "still communicating?" question with the last contact time | 216 s |

| 5 | 2026-12-11 09:26 | Telemetry fixed (G26); router rule 2 **splits** a range at the Analytics retention boundary | **Same full story, and the tiers are right**: incidents, alerts and process events from **Analytics**; script, DNS, firewall, network sessions and ISE from the **lake**. Checked in telemetry (below) | 174 s |

Run 4 trace: operation `272795afa63189e27a982466db6f72dc`; run 5: `7891a5be0a0c58d6e012d07bfc044811`.

### Run 5, from telemetry

| Tier | Reason | Queries | Rows | Query time |
|---|---|---|---|---|
| Analytics | `analytics_first` | 13 | 12 | 6.0 s |
| Lake | `lake_only_source` (expand_to_lake) | 16 | 45 | 73.6 s |
| Lake | `table_lake_only` | 1 | 2 | 6.1 s |
| Model | 10 calls | | 102,307 input / 7,454 output tokens | 106.5 s |

Lake queries are about **12 times slower per query** than Analytics queries (4.6 s against 0.5 s on average), and the model
takes most of the remaining time. Run 5 used no range older than 90 days, so it doesn't show the split itself; the split is
covered by unit tests and by `scripts/checks/check_query_tools.py` (200 days → 90 days Analytics + 110 days lake).

Direct check of the expansion's count query (test app, app-only): **19 lake-only tables in one union query, 8.1 s**.

## Observations

- **The expansion works**: one count query, then details only for tables with hits, found evidence in sources the model
  didn't know by name.
- **Run 4 routed Analytics tables to the lake** (`outside_analytics_retention`). Not the catalogue: every Analytics table
  reports 90 days. Most likely the model asked for ranges longer than 90 days, and rule 2 then sent the **whole** query
  to the lake `[Inference]`: the spans that would show it were lost (G26). Fixed by design: rule 2 now splits the range,
  so the part inside the retention always runs on Analytics (run 5).
- **Test data realism:** the agent noticed the reserved names (`.invalid`, `203.0.113.x`) and the script's "harmless"
  comment, and hedged its conclusions. Correct behaviour, but it weakens the demo; plausible fictitious names would help.
- **Latency:** cross-source runs take 2 to 4 minutes, mostly model turns and lake queries (4 to 10 s each).
- Gotcha found on the way: an `azd deploy` moved to the background fails with `AzureCLICredential: signal: killed`; run
  it in the foreground.

## Telemetry (2026-12-11)

Runs 1 to 4 left no agent, model, tool or `sentinel.query` spans in Application Insights: only the platform's HTTP
calls and the logs arrived. Cause: `configure_azure_monitor` (azure-monitor-opentelemetry 1.8.11) defaults to a
**rate-limited sampler**. A local reproduction with an in-memory recorder showed every span produced and sampled
under ratio 1.0. Fix: `sampling_ratio=1.0` ([investigator.py](../../services/agent/investigator.py)). Tried first: letting the
hosting library configure telemetry itself; its exporter then sent without a token (401 *Unauthorized*, Entra-only
Application Insights) although `APPLICATIONINSIGHTS_AUTH_MODE=entra` was set, so that path was dropped.

After the fix (trace `bc4fe3965c74c966d3e08fb6b1e460ae`, one `expand_to_lake` for the host): `invoke_agent`, 2 `chat`,
`execute_tool expand_to_lake`, 6 `sentinel.query` (count query 5.8 s, then 5 detail queries of 3.1 to 5.6 s, all
`lake_only_source`) and 6 Graph `runHuntingQuery` calls. Model spans carry token counts (`gen_ai.usage.*`); no message
content is recorded.

## Conclusion

The agent can investigate across Analytics and lake-only sources with its own identity, and the code decides where
and how much it searches. Each piece of evidence stays on its tier (run 5). Next: the benchmark (O3).
