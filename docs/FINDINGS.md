# Findings — Sentinel Data Lake agent POC: a Foundry hosted agent investigating incidents through the Sentinel MCP server

**Date:** 2026-12-10 (in progress) · **Versions tested:** see [experiment 00](experiments/00-environment.md)

## Summary

In progress. For a tenant onboarded to Sentinel after 23 September 2026 (integrated SIEM and data lake), the standard
Sentinel MCP path to the lake is the **Triage** collection (`RunAdvancedHuntingQuery`). The Data exploration collection
(`query_lake`) and the lake KQL REST API answer `TenantNotFound`. The Triage tools work with a user's delegated token.
Their resource app has no app roles; an app-only identity reads the same lake data through Microsoft Graph advanced
hunting (`ThreatHunting.Read.All`), tested with an app registration ([01](experiments/01-app-only-lake-access.md)).

## Answers

### Q1 — Can a Foundry hosted agent, with app-only identity, investigate Sentinel incidents through the standard Sentinel MCP server, querying the Analytics tier first and the Data Lake only when needed, and at what cost and latency per query?

**Connectivity, routing and cost answered for the test data.** The deployed agent answered the reference question on
incident XYZ001 correctly in 53 s, with the incident and process events from the Analytics tier and the script from
the lake ([02](experiments/02-reference-question.md)). With 20 security sources, mostly lake only, it rebuilt the whole
story (email, process chain, DNS, firewall download, last contact) across 8 sources in 216 s, through `expand_to_lake`,
which lets code decide where and how much it searches ([03](experiments/03-cross-source-investigation.md)). Telemetry
confirms each piece of evidence stays on its tier: 13 Analytics queries (6 s) and 17 lake queries (80 s), 10 model
calls with 102k input tokens, 174 s end to end. Over 6 questions run 3 times, an investigation costs $0.001 to
$0.014 in model tokens at public list price and takes 17 s to 4 minutes; lake queries dominate the time, and their cost
depends on the GB analyzed, to measure on customer volumes ([04](experiments/04-benchmark.md)). Setup works: a Sentinel workspace connected to the Defender portal, and the lake turned on by a
retention change in Table management ([00](experiments/00-environment.md) steps 1 to 11). For this onboarding, the MCP
Data exploration collection and the lake KQL API are not available (404 `TenantNotFound` for 20 hours, steps 12 to 15). The
Triage collection answers with a delegated token: 185 tables, `SecurityIncident` queryable (step 18). Lake-only rows
are readable about 90 minutes after ingestion through Triage (user token) and through Graph advanced hunting **app-only**
(3.35 s for 5 rows), but not through the Log Analytics query API ([01](experiments/01-app-only-lake-access.md)). The deployed hosted
agent read them with its **own identity**, through its tier router (36.9 s end to end). Triage MCP rejects an
app-only token with 401 ([GOTCHAS](../GOTCHAS.md) G19), so the standard MCP server serves only user-delegated agents. Cost and latency: not measured yet.

## What we would do differently

- Test data can't be backdated more than 2 days (G24): history beyond the Analytics retention is shown only in unit tests.
- Synthetic data uses reserved names (`.invalid`, `203.0.113.x`); the agent rightly hedges on them. Plausible fictitious names would make the demo stronger.
- Lake query cost was only bounded (test data ~1 MB): measure GB analyzed per query on customer volumes.
- One run in 18 hit the model's token rate limit after 87 tool queries; capping tool calls (30) and run time (300 s) and retrying 429s fixed it.
- Answer quality wasn't evaluated: one question missed an Analytics-tier fact in all 3 runs. Add an evaluation with expected facts per question.
