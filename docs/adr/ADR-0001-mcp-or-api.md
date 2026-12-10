# ADR-0001 — Sentinel MCP Triage collection for the lake, Log Analytics API for the Analytics tier, one tool interface

**Status:** proposed (revised 2026-12-10 after [experiment 00](../experiments/00-environment.md)) · **Date:** 2026-12-08

## Context

The agent must reach Sentinel through the standard Microsoft Sentinel MCP server, and may use documented REST APIs
only where the MCP server cannot meet a requirement ([PRD](../PRD.md) O1). The agent must query the Analytics tier
first (O2), so it needs a way to query both tiers, and incident data (SecurityIncident, SecurityAlert).

**What changed (2026-12-10).** This tenant was onboarded with the **integrated** Sentinel SIEM and data lake
experience (after 23 September 2026). There, the Data exploration collection (`query_lake`) and the lake KQL REST API
answer 404 `TenantNotFound`, and the documented way to query the built-in lake tier is the **Triage** collection
(`RunAdvancedHuntingQuery`) ([what's new](https://learn.microsoft.com/azure/sentinel/whats-new); experiment 00 steps
12 to 18; [GOTCHAS](../../GOTCHAS.md) G17 to G19). The first version of this ADR chose Data exploration; it does not
apply to new tenants.

| # | Assumption | Status | Evidence |
|---|---|---|---|
| A1 | The Data exploration collection (`https://sentinel.microsoft.com/mcp/data-exploration`, `query_lake`) serves tenants onboarded with the integrated experience | **refuted** in this tenant: 404 `TenantNotFound`, still after 20 hours | Experiment 00 steps 13, 15; [Microsoft Q&A, same symptom](https://learn.microsoft.com/answers/questions/6081868/microsoft-sentinel-data-exploration-mcp-returns-te) |
| A2 | An MCP tool queries Analytics-tier Sentinel tables | **confirmed**: Triage `RunAdvancedHuntingQuery` resolves `SecurityIncident` (schema returned, 0 rows) and lists 185 tables | Experiment 00 step 18 |
| A3 | Analytics-tier data is mirrored to the lake by default, with 90 to 120 minutes of delay for new tables and tier changes | confirmed | [Table tiers](https://learn.microsoft.com/azure/sentinel/manage-table-tiers-retention), [Lake onboarding](https://learn.microsoft.com/azure/sentinel/datalake/sentinel-lake-onboarding) |
| A4 | Triage `RunAdvancedHuntingQuery` queries the built-in lake tier | **conflict**: "what's new" says yes; the Triage page says "You can't query data in Microsoft Sentinel lake" | [What's new](https://learn.microsoft.com/azure/sentinel/whats-new), [Triage collection](https://learn.microsoft.com/azure/sentinel/datalake/sentinel-mcp-triage-tool); checked by the lake-only table `LakeProbe_CL` (experiment 00 step 19) |
| A5 | The Triage collection accepts an app-only token | **assumed no**: its resource app (*Sentinel Platform Services*) exposes one delegated scope and no app roles | Experiment 00 step 17; G19 |
| A6 | The Log Analytics query API accepts client-credential and managed-identity tokens | confirmed; one page conflicts (403 `UnauthorizedClient`) | [Access the API](https://learn.microsoft.com/azure/azure-monitor/logs/api/access-api), [Timeouts](https://learn.microsoft.com/azure/azure-monitor/logs/api/timeouts) |
| A7 | Microsoft Graph advanced hunting (`POST /security/runHuntingQuery`) supports app-only access | confirmed: application permission `ThreatHunting.Read.All` | [runHuntingQuery](https://learn.microsoft.com/graph/api/security-security-runhuntingquery) |
| A8 | Graph `runHuntingQuery` reads the same tables as Triage `RunAdvancedHuntingQuery`, including the lake tier | assumed: Triage results come in Graph's `huntingQueryResults` format | Experiment 00 step 18 `[Inference]` |
| A9 | "Can't be used with delegated access" (Triage page) means cross-tenant delegated administration, not delegated user tokens | confirmed by use: the deployer's own delegated token works in VS Code | Experiment 00 step 18 |

## Decision

The agent sees **two tools with one interface** (`run_query(tier, kql, time_range) -> QueryResult`), behind which:

| Path | Implementation | Why |
|---|---|---|
| Analytics tier, incidents and alerts | Log Analytics query API, agent identity | App-only is documented (A6); fresh incidents are only in the Analytics tier (A3) |
| Data lake (app-only, the agent) | Microsoft Graph `runHuntingQuery`, agent identity with `ThreatHunting.Read.All` | The documented app-only API behind advanced hunting (A7); the only lake path left that can match R1 if A5 holds |
| Data lake (standard MCP, comparison) | Sentinel MCP Triage collection, `RunAdvancedHuntingQuery`, delegated user token | The standard MCP path for this onboarding; measured side by side so the report can show what MCP gives and what it needs |

The Data exploration collection and the lake KQL REST API are dropped for this tenant (A1). Both come back if Microsoft
confirms that they serve integrated-onboarding tenants. **Pending the owner's confirmation:** app-only stays the
agent's identity model (R1); the alternative is to switch the agent to delegated tokens and use Triage MCP directly.

## Why hard to reverse

The tool interface is what the router, the telemetry and the benchmark measure. Changing which path serves which tier
changes every cost and latency figure of the report, and the roles of the agent's identity.

## Consequences

- The lake is reached through Microsoft Graph, not MCP, for the app-only agent; the report states it, with A1 and A5 as the reasons.
- The agent identity needs the Graph application permission `ThreatHunting.Read.All` (admin consent) instead of the Security Reader directory role for MCP; [ADR-0002](ADR-0002-authentication.md) and R6 follow.
- Advanced hunting may not expose a tier per row: the router learns the tier from the table's plan and the time range, not from the result.
- Experiment 01 checks A4 (lake-only rows through Triage), A5 (app-only token to Triage) and A7/A8 (agent identity through Graph, same rows).

## Alternatives

| Option | Why not (now) |
|---|---|
| Data exploration collection (`query_lake`) | 404 `TenantNotFound` for integrated-onboarding tenants (A1) |
| Lake KQL REST API | Same 404 (experiment 00 step 12) |
| Delegated tokens only, Triage MCP for everything | Contradicts R1 (app-only); kept as the alternative if the owner relaxes R1 |
| MCP only, Analytics data read through the lake mirror | Fresh incidents are not in the lake for up to two hours (A3) |
