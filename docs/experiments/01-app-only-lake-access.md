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

## Conclusion

- **The lake can be read app-only**, through Microsoft Graph advanced hunting with `ThreatHunting.Read.All`. Lake-only rows
  came back about 90 minutes after ingestion, as documented for new tables ([G5](../../GOTCHAS.md)).
- **The Triage MCP collection reads the lake tier** too, with a delegated token. This matches [what's new](https://learn.microsoft.com/azure/sentinel/whats-new).
- **The Log Analytics query API doesn't return lake-only rows** (0 rows for the same query): the Analytics and lake
  paths are cleanly separated, which is what the tier router relies on.
- Still open: whether the **Foundry agent identity** can hold the Graph application permission (ADR-0002 B13), and
  whether Triage accepts an app-only token (U1). Both are tested once the hosted agent is deployed.
