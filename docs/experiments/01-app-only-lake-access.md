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
| Script | [01_smoke_query_tools.py](../../scripts/checks/check_query_tools.py) with the agent's tools ([query_tools.py](../../services/mcp-server/sentinel_tools/query_tools.py)) and router |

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
| 10:5x | Triage MCP `initialize` ([03_triage_app_only.py](../../archive/triage_app_only.py)) | **Test app, app-only** (client credentials, scope `4500ebfb-…/.default`) | Entra issues the token (`aud` = Sentinel Platform Services, `idtyp: app`, no `roles`); Triage answers **HTTP 401 "Failed to authenticate the request token"** |
| 11:08 | Triage MCP `initialize`, from a temporary tool in the deployed agent (removed afterwards) | **Agent identity**, app-only | Same token shape (`aud` = Sentinel Platform Services, `idtyp: app`, no `roles`); **HTTP 401** "Failed to authenticate the request token" |

## Conclusion

- **The lake can be read app-only**, through Microsoft Graph advanced hunting with `ThreatHunting.Read.All`. Lake-only rows
  came back about 90 minutes after ingestion, as documented for new tables ([G5](../../GOTCHAS.md)).
- **The Triage MCP collection reads the lake tier** too, with a delegated token, as the
  [what's new](https://learn.microsoft.com/azure/sentinel/whats-new) page describes for tenants onboarded after September 2026.
  paths are cleanly separated, which is what the tier router relies on.
- **The Foundry agent identity can hold the Graph application permission and use it**: the deployed hosted agent read the
  lake-only rows with its own identity, through its tier router (ADR-0002 B13 answered).
- **Triage MCP answered 401 to the app-only tokens tried**, at `initialize`, both for an app registration and for the
  **deployed agent's own identity**. Those tokens were for Sentinel Platform Services, not for the application Triage
  takes tokens for: see the [correction](#correction-2026-12-31).

## Retest 2026-12-29

**Why:** the [Sentinel MCP connector reference](https://learn.microsoft.com/mcp-servers/reference/m/sentinelmcp/) now
lists a *Service principal authentication* connection (auth ID `servicePrincipalAuth`, client ID, secret and tenant;
managed identity for Logic Apps only). Does any Sentinel MCP path now accept an identity without a user?

**Versions:** Triage collection `https://sentinel.microsoft.com/mcp/triage` (MCP protocol `2025-06-18`); Logic Apps
managed API `sentinelmcp` (francecentral, API version 2016-06-01); Microsoft Graph v1.0 `security/runHuntingQuery`;
azd 1.41.0, Azure CLI 2.88.0, azure-identity 1.27.1.

**Setup:** the test app of `infra/hunting-test-app.tf` restored from commit 5cddd69 for the
retest (Graph `ThreatHunting.Read.All` with admin consent, Log Analytics Reader and Microsoft Sentinel Reader on the
SIEM workspace, 7-day secret in Key Vault), removed afterwards. Lake-only table: `CyberArkPam_CL` (plan Auxiliary,
test data loaded on 2026-12-19; `LakeProbe_CL` no longer exists). Queries: `SecurityIncident | take 1` and
`CyberArkPam_CL | where TimeGenerated > ago(30d) | summarize Rows = count()`.

**Before the calls:**

- The Sentinel Platform Services app (`4500ebfb-…`) still has **no app roles** and one delegated scope,
  `SentinelPlatform.DelegatedAccess` (`az ad sp show`, 09:50 UTC). No Learn page read for this retest names an
  application permission or app role for Sentinel MCP.
- The connector's `servicePrincipalAuth` connection uses the client-credentials grant for the same resource,
  `4500ebfb-…` (managed API `connectionParameterSets`). The connector's Logic Apps definition (francecentral) has
  **one action, Entity Analyzer** (`POST /aiprimitives/analysis`); the Data exploration, Graph and Knowledge Objects
  MCP operations listed on the reference page are not offered as Logic Apps actions, and there is no Triage operation.

| Time (UTC) | Path | Identity | Call | Result |
|---|---|---|---|---|
| 10:38 | Triage MCP | Test app, app-only, scope `4500ebfb-…/.default` (`aud` Sentinel Platform Services, `idtyp: app`, no `roles`, no `scp`) | `initialize` | **HTTP 401** `{"Error": "Failed to authenticate the request token"}`; `tools/list` and the queries not reached |
| 10:38 | Triage MCP | Test app, scope `https://sentinel.microsoft.com/.default` | token request | Entra: AADSTS500011, resource principal not found in the tenant (no such scope) |
| 10:38 | Graph `runHuntingQuery` | Test app, app-only (`aud` Graph, `idtyp: app`, `roles: ThreatHunting.Read.All`) | `SecurityIncident \| take 1` | **HTTP 200**, 1 row (an XYZ001 incident), 4.2 s |
| 10:38 | Graph `runHuntingQuery` | Same | `CyberArkPam_CL` count | **HTTP 200**, `Rows = 1442`, 4.0 s |
| 10:41 | Sentinel MCP connector | Test app, `servicePrincipalAuth` connection | create the API connection | Status **Connected** (Entra issued the client-credentials token) |
| 10:42 | Sentinel MCP connector, Consumption Logic App | Same connection | Entity Analyzer (`workspaceId`, `lookBackDays: 7`, a URL entity) | **HTTP 404** `{"code": "TenantNotFound", "message": "Tenant not registered"}`: the answer the Data exploration collection gave this tenant with a delegated token ([00](00-environment.md) steps 13, 15) |
| 11:04 | Triage MCP, from a temporary tool in the deployed agent (agent version 24; removed, version 25 deployed at 11:07) | **Agent identity**, app-only (`aud` Sentinel Platform Services, `idtyp: app`, no `roles`, no `scp`) | `initialize` | **HTTP 401** `{"Error": "Failed to authenticate the request token"}`; `tools/list` and the queries not reached |

**Roles for the connector:** the call stopped at 404 `TenantNotFound` before any role check could be seen, so which
workspace or Defender roles a service principal needs there is still unknown; the test app held Microsoft Sentinel
Reader and Log Analytics Reader on the workspace.

**What changed since 2026-12-10:**

- Nothing for Triage: an app-only token for Sentinel Platform Services is still issued and still refused with 401 at
  `initialize`, for the test app and for the deployed agent's own identity; the resource app still has no app roles.
- New: the Sentinel MCP connector accepts a service-principal connection, but in Logic Apps it exposes only Entity
  Analyzer, which answered 404 `TenantNotFound` for this tenant (onboarded with the integrated experience after
  September 2026). It does not run KQL queries, so it can't replace `run_query` even where it works.
- Unchanged: Graph advanced hunting reads Analytics and lake-only tables app-only with `ThreatHunting.Read.All`.
- Documentation to watch: the [advanced hunting overview](https://learn.microsoft.com/defender-xdr/advanced-hunting-overview#quotas-and-usage-parameters)
  (dated 2026-12-16, read 11:10 UTC) says data stored only in the Sentinel data lake isn't available in advanced
  hunting, while the [Sentinel what's new](https://learn.microsoft.com/azure/sentinel/whats-new) page points
  integrated-onboarding tenants to advanced hunting for the lake. In this tenant, `CyberArkPam_CL` (plan Auxiliary,
  checked with `az monitor log-analytics workspace table show`) returned 1,442 rows through Graph at 10:38. Action:
  rerun the Graph baseline when either page changes; the agent's lake path depends on it.

**Conclusion:** on 2026-12-29 no Sentinel MCP path ran a query without a user in this tenant. The agent keeps
reading the lake through Graph advanced hunting behind our MCP server ([ADR-0005](../adr/ADR-0005-mcp-server.md)).
Action: retest when the Sentinel MCP pages mention app-only access for the Triage or Data exploration collections, or
when the resource app gets app roles ([retest plan](../RETEST-PLAN.md)).

**Removed after the retest:** Logic App `la-retest01-sentinelmcp` and API connection `retest01-sentinelmcp` (deleted
10:44 UTC, none left in the resource group); the test app registration, its service principal, Graph app role
assignment, two workspace role assignments, secret and Key Vault secret (`azd provision` with the file removed,
8 destroyed, 10:50 UTC); the agent's temporary probe tool (deployed as version 24 at 11:03, removed with version 25 at
11:07 UTC, which lists only its usual tools).

## Correction 2026-12-31

The app-only tests above, on 2026-12-10 and 2026-12-29, used tokens for Sentinel Platform Services (`4500ebfb-…/.default`).
They do not show how Triage treats app-only tokens:

- **A user's token for that audience gets the same 401** from Triage (delegated `SentinelPlatform.DelegatedAccess`, from our
  own app registration).
- **Triage takes tokens for the application *Microsoft Defender Mcp*** (`7b7b3966-1961-47b5-b080-43ca5482e21c`), scope
  `https://sentinel.microsoft.com/mcp/triage/MCP.Read.All`: the same user and app registration then got 27 tools and ran a
  hunting query. The 401 answer names the metadata that lists this scope
  (`https://sentinel.microsoft.com/mcp/triage/.well-known/oauth-protected-resource`). The metadata read in
  [experiment 00](00-environment.md) step 17, at another address, lists the Sentinel Platform Services scope.
- **App-only access to Triage is therefore open again.** Microsoft Defender Mcp exposes one delegated scope and no app role,
  so an app-only token would carry no permission; whether Triage accepts one was not tested.

What the POC runs is unchanged: the agent reads the lake through Graph advanced hunting with its own identity. The user
route is shown in a follow-up sample.
