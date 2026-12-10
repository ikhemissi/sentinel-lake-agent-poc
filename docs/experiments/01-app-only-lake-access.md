# 01 — App-only access to the data lake

**Date:** 2026-12-10 · **Versions:** Microsoft Graph v1.0 `security/runHuntingQuery`; Sentinel MCP Triage collection (`https://sentinel.microsoft.com/mcp/triage`); Log Analytics query API v1; azuread provider 3.10, azurerm 4.81, azapi 2.14

## Goal

Answer [Q1.1](../QUESTIONS.md) and the unknowns U1, U2 and U6: can an identity **without a user** read lake-only data,
and through which path? Compare it with the standard Sentinel MCP path (Triage) and the Analytics path.

## Setup

| Item | Value |
|---|---|
| Lake-only data | `LakeProbe_CL`, plan **Auxiliary** (Sentinel "Data Lake tier"), 5 rows sent at 08:25 UTC ([00](00-environment.md) step 19) |
| App-only identity | A test app registration standing in for the agent identity ([hunting-test-app.tf](../../infra/hunting-test-app.tf)): Graph application permission `ThreatHunting.Read.All` (admin consent), Log Analytics Reader and Microsoft Sentinel Reader on the SIEM workspace; 7-day secret in Key Vault |
| Delegated identity | The deployer, signed in to VS Code (Triage MCP) and the Azure CLI |
| Script | [01_smoke_query_tools.py](../../src/01_smoke_query_tools.py) with the agent's tools ([query_tools.py](../../src/sentinel_agent/query_tools.py)) and router |

## Steps and result

All on 2026-12-10, query `LakeProbe_CL | where ProbeId == "<probe id>"`, time range the last day.

| Time (UTC) | Path | Identity | Result |
|---|---|---|---|
| 08:26 | Triage `RunAdvancedHuntingQuery` | Deployer (delegated) | Error: *Failed to resolve table … 'LakeProbe_CL'* (table too new) |
| 09:16 | Triage `RunAdvancedHuntingQuery` | Deployer (delegated) | Same error; the rule's metrics show 5 rows received, 0 dropped |
| 09:16 | Log Analytics query API | Deployer | Table found, 0 rows |
| 09:5x | Graph `runHuntingQuery` (`SecurityIncident`) | Deployer (Azure CLI token) | **403** *Missing application scopes … ThreatHunting.Read.All* |
| 09:5x | Graph `runHuntingQuery` (`SecurityIncident`) | **Test app, app-only** | Schema, 0 rows, 1.7 s |
| 09:55 | Graph `runHuntingQuery` | **Test app, app-only** | **5 rows**, 1,426 bytes, 3.35 s |
| 09:55 | Triage `RunAdvancedHuntingQuery` | Deployer (delegated) | **5 rows** (`summarize` → `Rows = 5`) |
| 09:56 | Log Analytics query API | Deployer | **0 rows**, 948 ms |
| 09:5x | Log Analytics query API | Test app | 403 `InsufficientAccessError` (roles assigned minutes before; to retry) |
| 10:42 | **Deployed hosted agent** (`run_query` → router → Graph `runHuntingQuery`) | **Agent identity** (`agentIdentity`, Graph `ThreatHunting.Read.All` granted by the postdeploy hook) | **5 rows**; routed to the lake with reason `table_lake_only`; 36.9 s end to end (model calls included) |
| 10:5x | Triage MCP `initialize` ([03_triage_app_only.py](../../src/03_triage_app_only.py)) | **Test app, app-only** (client credentials, scope `4500ebfb-…/.default`) | Entra issues the token (`aud` = Sentinel Platform Services, `idtyp: app`, no `roles`); Triage answers **HTTP 401 "Failed to authenticate the request token"** |
| 11:08 | Triage MCP `initialize`, from a temporary tool in the deployed agent (removed afterwards) | **Agent identity**, app-only | Same token shape (`aud` = Sentinel Platform Services, `idtyp: app`, no `roles`); **HTTP 401** "Failed to authenticate the request token" |

## Conclusion

- **The lake can be read app-only**, through Microsoft Graph advanced hunting with `ThreatHunting.Read.All`. Lake-only rows
  came back about 90 minutes after ingestion, as documented for new tables ([G5](../../GOTCHAS.md)).
- **The Triage MCP collection reads the lake tier** too, with a delegated token. This matches [what's new](https://learn.microsoft.com/azure/sentinel/whats-new).
- **The Log Analytics query API doesn't return lake-only rows** (0 rows for the same query): the Analytics and lake
  paths are cleanly separated, which is what the tier router relies on.
- **The Foundry agent identity can hold the Graph application permission and use it**: the deployed hosted agent read the
  lake-only rows with its own identity, through its tier router (ADR-0002 B13 answered).
- **Triage MCP refuses app-only tokens**: an app-only token for its audience is issued but rejected with 401 at
  `initialize`, both for an app registration and for the **deployed agent's own identity**.
