# ADR-0001 — Sentinel MCP for the lake, Log Analytics API for the Analytics tier, one tool interface

**Status:** proposed · **Date:** 2026-12-08

## Context

The agent must reach Sentinel through the standard Microsoft Sentinel MCP server, and may use documented REST APIs
only where the MCP server cannot meet a requirement ([PRD](../PRD.md) O1). The agent must query the Analytics tier
first (O2), so it needs a way to query both tiers, and incident data (SecurityIncident, SecurityAlert).

| # | Assumption | Status | Evidence |
|---|---|---|---|
| A1 | The Data exploration collection is at `https://sentinel.microsoft.com/mcp/data-exploration`, with `search_tables(query, workspaceId?)`, `query_lake(query, workspaceId?)` and `list_sentinel_workspaces()` | confirmed (prerelease) | [Data exploration collection](https://learn.microsoft.com/azure/sentinel/datalake/sentinel-mcp-data-exploration-tool) |
| A2 | No MCP tool queries the Analytics tier (Log Analytics workspace) directly; `query_lake` runs against data lake workspaces | assumed (no such tool listed) | [Tool collections overview](https://learn.microsoft.com/azure/sentinel/datalake/sentinel-mcp-tools-overview) |
| A3 | Analytics-tier data is mirrored to the lake by default, from onboarding onwards, with 90 to 120 minutes of delay for new tables and tier changes | confirmed | [Table tiers](https://learn.microsoft.com/azure/sentinel/manage-table-tiers-retention), [Lake onboarding](https://learn.microsoft.com/azure/sentinel/datalake/sentinel-lake-onboarding) |
| A4 | The Triage collection (`ListIncidents`, `GetIncidentById`, …) reads Defender and Sentinel APIs, not the lake, and "can't be used with delegated access" | confirmed | [Triage collection](https://learn.microsoft.com/azure/sentinel/datalake/sentinel-mcp-triage-tool) |
| A5 | The Triage collection works with an app-only identity | unknown | — |
| A6 | The Log Analytics query API (`https://api.loganalytics.azure.com/v1/workspaces/{id}/query`) accepts client-credential and managed-identity tokens | confirmed; one page conflicts (403 `UnauthorizedClient`) | [Access the API](https://learn.microsoft.com/azure/azure-monitor/logs/api/access-api), [Timeouts](https://learn.microsoft.com/azure/azure-monitor/logs/api/timeouts) |
| A7 | The lake KQL REST API (`POST https://api.securityplatform.microsoft.com/lake/kql/v2/rest/query`) accepts a service principal | confirmed; the token audience is not stated | [Lake KQL query API](https://learn.microsoft.com/azure/sentinel/datalake/kql-queries-api) |
| A8 | `query_lake` can return the SecurityIncident and SecurityAlert tables | unknown | — |

## Decision

The agent sees **two tools with one interface** (`run_query(tier, kql, time_range) -> QueryResult`), behind which:

| Path | Implementation | Why |
|---|---|---|
| Data lake | Sentinel MCP server, Data exploration collection: `list_sentinel_workspaces` once, `search_tables` for discovery, `query_lake` for queries | The standard path the customer asked for |
| Analytics tier, incidents and alerts | Log Analytics query API | No MCP tool queries the Analytics tier (A2); the lake lags 90 to 120 minutes behind it (A3), so a fresh incident is only in the Analytics tier |
| Data lake, fallback | Lake KQL REST API, same `QueryResult` | Used only if experiment 01 shows that the MCP server refuses an app-only token (see [ADR-0002](ADR-0002-authentication.md)); the reason is recorded in [GOTCHAS.md](../../GOTCHAS.md) |

The Triage collection is not used: the incident is read from SecurityIncident and SecurityAlert in the Analytics tier,
which needs no Defender API and keeps one query language. If A5 proves true it can be added later as a third tool.

## Why hard to reverse

The tool interface is what the router, the telemetry and the benchmark measure. Changing which path serves which tier
changes every cost and latency figure of the report, and the roles of the agent's identity.

## Consequences

- The Analytics tier is read through a REST API, not MCP: the report states it, with A2 as the reason.
- Each tool result carries its tier, row count, bytes returned and latency, so the router and the benchmark need no
  knowledge of MCP or REST.
- Experiment 01 must check A5 to A8 before step 4.

## Alternatives

| Option | Why not |
|---|---|
| MCP only, Analytics data read through the lake mirror | Fresh incidents are not in the lake for up to two hours (A3); the routing objective (Analytics first) could not be shown |
| REST APIs only | The customer asked for the standard MCP server; the POC must show whether it works |
| Triage collection for incidents | Its app-only support is unknown (A5); a second query surface to measure for little gain in the POC |
