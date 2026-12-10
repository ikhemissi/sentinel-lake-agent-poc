# Findings — Sentinel Data Lake agent POC: a Foundry hosted agent investigating incidents through the Sentinel MCP server

**Date:** 2026-12-10 (in progress) · **Versions tested:** see [experiment 00](experiments/00-environment.md)

## Summary

In progress. For a tenant onboarded to Sentinel after 23 September 2026 (integrated SIEM and data lake), the standard
Sentinel MCP path to the lake is the **Triage** collection (`RunAdvancedHuntingQuery`). The Data exploration collection
(`query_lake`) and the lake KQL REST API answer `TenantNotFound`. The Triage tools work with a user's delegated token.
Their resource app has no app roles, so an app-only agent probably needs Microsoft Graph advanced hunting instead.

## Answers

### Q1 — Can a Foundry hosted agent, with app-only identity, investigate Sentinel incidents through the standard Sentinel MCP server, querying the Analytics tier first and the Data Lake only when needed, and at what cost and latency per query?

**Partly answered.** Setup works: a Sentinel workspace connected to the Defender portal, and the lake turned on by a
retention change in Table management ([00](experiments/00-environment.md) steps 1 to 11). For this onboarding, the MCP
Data exploration collection and the lake KQL API are not available (404 `TenantNotFound` for 20 hours, steps 12 to 15). The
Triage collection answers with a delegated token: 185 tables, `SecurityIncident` queryable (step 18). Open: whether
Triage reads lake-only data (the documentation conflicts; the `LakeProbe_CL` test is running, step 19), whether the
agent identity can call it app-only (unlikely, [GOTCHAS](../GOTCHAS.md) G19), and the Graph advanced hunting alternative
([ADR-0001](adr/ADR-0001-mcp-or-api.md)). Cost and latency: not measured yet.

## What we would do differently

TODO: limits of the spike, open points, what to try next.
