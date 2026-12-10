# 02 — The reference question, end to end

**Date:** 2026-12-10 · **Versions:** agent `sentinel-investigator` (Agent Framework core 1.27.0, foundry 2.0.0, foundry-hosting 1.0.0b261015), model gpt-6-luna 2026-09-22 (DataZoneStandard), Graph v1.0 `runHuntingQuery`, Log Analytics query API v1

## Goal

[PRD](../PRD.md) reference query, answered by the deployed agent with its own identity: *"Investigate the incident
XYZ001 and show me the script which was used to trigger it"*. Checks [Q1.2](../QUESTIONS.md) (the tier router in a real
investigation) and gives first latency figures for Q1.3.

## Setup

| Data | Table | Tier | Loaded (UTC) |
|---|---|---|---|
| 4 process events (Word → cmd → encoded PowerShell → scheduled task) | `ScenarioProcessEvents_CL` | Analytics | 10:08 |
| The script's content | `ScenarioScriptArchive_CL` | Lake only | 10:08, queryable at 11:40 at the latest |
| Alert and incident, raised by the analytics rule "XYZ001 - Encoded PowerShell command" | `SecurityAlert`, `SecurityIncident` | Analytics | 10:18 onwards |
| 482 firewall and network sessions (stage 1 lake data) | `ScenarioNetworkSessions_CL` | Lake only | 11:35, **not yet queryable** during this run |

## Result (11:40 UTC)

| | |
|---|---|
| Answer | Correct: names the script (`update-check.ps1`), quotes its content exactly, links it to the encoded PowerShell command, the user, the host and the alert |
| Tiers | Incident, alert and process event from the **Analytics tier**; script content from the **data lake**, each labelled in the answer |
| Identity | The agent identity only (Log Analytics Reader, Graph `ThreatHunting.Read.All`) |
| End to end | **53.3 s** (several model calls and tool calls) |
| Self-correction | Its first `SecurityIncident` query returned HTTP 400; it inspected the table and retried |
| Honesty | It said the evidence doesn't show the download happened: the network sessions weren't in the lake yet |
| Side effect | 4 incidents titled XYZ001: the rule fired on each 5-minute run before the 1-hour suppression was added |

Trace in Application Insights: operation `6018e7c2461a44f5c58fa0b019af4b5b`.

## Conclusion

The agent answers the reference question with its own identity, mixing both tiers as designed: Analytics for what is
recent and indexed, the lake for the lake-only archive. Next: rerun once the network sessions are queryable (the
download should then be confirmed from the lake), and measure tokens, tool calls and cost per run (benchmark, O3).
