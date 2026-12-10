# 00 — Environment

**Date:** 2026-12-09 · **Versions:** Terraform 1.15.8, azurerm provider 4.81.0, azd 1.40.0, Azure CLI 2.88.0

## Goal

Record the environment every experiment runs in, so that results can be compared and retested.

## Setup

| Item | Value |
|---|---|
| Tenant | A Microsoft-managed test tenant, with no other Sentinel workspace in the subscription; the SIEM workspace becomes the **primary** workspace |
| Region | francecentral: supported for Sentinel SIEM and the data lake ([regions](https://learn.microsoft.com/azure/sentinel/geographical-availability-data-residency)) and for Foundry Agent Service ([regions](https://learn.microsoft.com/azure/foundry/agents/concepts/limits-quotas-regions)) |
| Deployer | A user with Global Administrator (PIM, time-bound) and Owner (unconditional, on the subscription) |
| Agent identity | Not deployed yet (step 2) |
| Infrastructure | `infra/`: resource group, Key Vault, telemetry workspace and Application Insights (`monitoring.tf`), and a separate **SIEM workspace** with Sentinel enabled (`sentinel.tf`) |

The SIEM workspace is kept separate from the telemetry workspace so that the agent's own traces are not billed by
Sentinel and are not mixed with the security data the agent reads.

## Steps

1. Roles for the deployer: Global Administrator activated in PIM; Owner on the subscription itself, not only inherited
   from a management group. Onboarding Sentinel to the Defender portal needs an **unconditional Owner role at
   subscription scope**, plus at least Security Administrator in Entra ID
   ([connect Sentinel to Defender](https://learn.microsoft.com/azure/sentinel/microsoft-sentinel-onboard)).
2. `azd env new`, `azd hooks run preprovision` (state backend), `azd provision --preview`: 7 to add, 0 to change, 0 to destroy.
3. `azd provision`: 7 resources added in 5 min 9 s.
4. Check: the Sentinel onboarding state of the SIEM workspace exists (no customer-managed key); the incidents API answers (0 incidents).
5. Defender portal: the SIEM workspace was already **Connected**, with no action. New Sentinel workspaces are connected automatically
   ([connect Sentinel to Defender](https://learn.microsoft.com/azure/sentinel/microsoft-sentinel-onboard)).
6. The deployer's Owner role turned out to be inherited from the management group only (PIM shows it as "Active permanent", member type
   *Inherited*). Added a direct Owner assignment on the subscription with `az role assignment create`.
7. Lake KQL API probe with a user token (`POST https://api.securityplatform.microsoft.com/lake/kql/v2/rest/query`, token audience
   `4500ebfb-89b6-4b14-a480-7f749797bfcd`): **HTTP 404 `TenantNotFound: Tenant not registered`**. Connecting the workspace did not provision the lake.
8. Registered the `Microsoft.SentinelPlatformServices` resource provider, and created a separate resource group, `rg-sentinel-lake-billing`, for the lake's
   billing. azd does not manage it, because deleting the lake's resource group suspends the lake
   ([onboard from Defender](https://learn.microsoft.com/azure/sentinel/datalake/sentinel-lake-onboard-defender)), and `azd down` deletes `rg-sentinel-lake-poc`.
9. Defender portal, 2026-12-09: the **Data lake → Start setup** page from the documentation does not exist in this tenant. Settings → Microsoft
   Sentinel shows only *SIEM workspaces* (our workspace is **Primary**) and *UEBA*. There is no Microsoft Sentinel menu and no *Data lake exploration* entry.
   Table settings are under **Setup and configuration → Data management → Data & connectors → Tables**.
10. Lake KQL API probed every 5 minutes from 12:23: still 404 `TenantNotFound`.
11. **Trigger found:** in Tables → `SecurityIncident` → Retention, we kept the **Analytics tier** (the *Data Lake tier* option is lake-only) and set
    total retention to 180 days. Before saving, the portal showed: *"The change you initiated enables data lake in your Microsoft Sentinel
    workspace … Microsoft Sentinel data lake billing will replace Azure Monitor billing."* After that: Analytics plan, retention 90, total 180
    (90 days in the lake). No `msg-resources-…` managed identity or `Microsoft.SentinelPlatformServices` resource appeared, and the portal did not ask
    for a billing resource group (`rg-sentinel-lake-billing` stays unused).
12. Lake KQL API probed every 5 minutes from 12:23 to 14:39 (including 108 minutes after step 11): **every answer was 404 `TenantNotFound`**.
13. Sentinel MCP server (`https://sentinel.microsoft.com/mcp/data-exploration`, user token, audience `4500ebfb-89b6-4b14-a480-7f749797bfcd`) at 14:45:
    the MCP `initialize` call returned **HTTP 404 `{"error":{"code":"TenantNotFound","message":"Tenant not registered"}}`**, as did `tools/call`.
14. Defender portal, Advanced hunting: no reference to the Analytics or Data Lake tiers (no tier or scope selector), although the
    [what's new](https://learn.microsoft.com/azure/sentinel/whats-new) page says lake data is queried from Advanced hunting.
15. 2026-12-10 08:41, about 20 hours after step 11: the lake KQL API and the MCP server `initialize` call **still answer 404 `TenantNotFound`**.
    `SecurityIncident` still shows Analytics plan, retention 90, total 180. There is still no `Microsoft.SentinelPlatformServices` resource and no
    `msg-resources-…` managed identity in the subscription.
16. **Why (documented):** the "what's new" page says customers onboarding after 23 September 2026 follow the integrated guidance, which includes
    *"Use Sentinel MCP triage collection to query data … Use the list advanced hunting tables tool to return a list of all available tables in the
    built-in data lake. Use the run hunting query tool to query the built-in lake tier."* Customers onboarded to the data lake before that date
    keep the earlier documentation ([what's new](https://learn.microsoft.com/azure/sentinel/whats-new)). A public question reports the same
    `TenantNotFound` from the Data Exploration endpoint for a workspace created in November 2026
    ([Microsoft Q&A](https://learn.microsoft.com/answers/questions/6081868/microsoft-sentinel-data-exploration-mcp-returns-te)).
17. Triage collection (`https://sentinel.microsoft.com/mcp/triage`), Azure CLI user token: **HTTP 401 "Failed to authenticate the request token"**,
    not `TenantNotFound`. Its protected-resource metadata (`/.well-known/oauth-protected-resource/mcp/triage`) lists the scope
    `4500ebfb-89b6-4b14-a480-7f749797bfcd/.default`. The CLI token has that audience but `scp: default`. The resource app (*Sentinel Platform
    Services*) exposes one delegated scope, `SentinelPlatform.DelegatedAccess`, and **no app roles**. Asking the CLI for that scope fails with
    **AADSTS65002** (first-party client not pre-authorized for this API). So the Triage tools can't be tested with Azure CLI tokens.
18. Triage collection through VS Code (the deployer's own sign-in), 2026-12-10 ~08:00 UTC: the server lists 27 tools. `FetchAdvancedHuntingTablesOverview`
    returns **185 tables**, including `SecurityIncident`, `SecurityAlert`, `SentinelHealth`, `SecurityEvent` (no `SigninLogs`: no connector yet).
    `RunAdvancedHuntingQuery` with `SecurityIncident | take 1` returns the 31-column schema and 0 rows (no incidents yet). The answer's
    `@odata.context` is `https://graph.microsoft.com/v1.0/$metadata#microsoft.graph.security.huntingQueryResults`: the tool answers in the
    Microsoft Graph advanced hunting (`runHuntingQuery`) format. Whether it calls that API is not documented `[Inference]`.
19. **Lake-only probe** (`infra/lake-probe.tf`, `src/00_send_lake_probe.py`), 2026-12-10: the custom table `LakeProbe_CL` uses table plan
    **Auxiliary**, which is the Sentinel *Data Lake tier* ([Auxiliary / Lake plan](https://learn.microsoft.com/azure/azure-monitor/logs/create-custom-table-auxiliary)).
    After creation: plan Auxiliary, retention 30, total 365. A **Direct** data collection rule sends rows to it; names of Direct rules are limited to
    30 characters. 5 rows sent at 08:25 UTC through the Logs Ingestion API with the deployer's identity (HTTP 204).
    Right after sending, `RunAdvancedHuntingQuery` answered *"Failed to resolve table or column expression named 'LakeProbe_CL'"*: a new table
    takes 90 to 120 minutes to appear ([G5](../../GOTCHAS.md)). Check again from about 10:15 UTC.
20. 09:55 UTC: the 5 rows are readable through Triage MCP and Graph advanced hunting, not through the Log Analytics query API. Details: [experiment 01](01-app-only-lake-access.md).

## Result

Steps 1 to 20 done. **Sentinel is ready:** the lake tier is on and the MCP Triage tools answer for the deployer. **Blocked:** in this tenant, on 2026-12-09, the lake turned on through Table management (the integrated
flow) is not recognised by the lake KQL API or the Sentinel MCP server about two hours later. Both answer 404 `TenantNotFound`. It is not a provisioning delay (still
404 about 20 hours later, step 15). The documentation explains it (step 16): with the integrated onboarding, the lake is queried through the MCP **Triage** collection, not the Data Exploration collection or the lake KQL API. Next: test the Triage tools with a client that is allowed to request `SentinelPlatform.DelegatedAccess` (VS Code).

The documentation says the data lake no longer needs a separate onboarding since September 2026: onboarding Sentinel and
connecting the workspace to the Defender portal is enough, and the lake tier is turned on per table in Table management
([what's new](https://learn.microsoft.com/azure/sentinel/whats-new)). In this tenant, on 2026-12-09, the connected
workspace alone did not provision the lake (step 7), and the Defender portal does not offer the separate data lake setup. The lake is turned on by the **first retention change in the Defender portal's Tables page** (step 11), with a confirmation prompt about the billing switch.
Experiment 01 checks first whether the MCP tools work with the built-in lake tier.
