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
5. **Portal, by hand:** in the Defender portal, connect the SIEM workspace as the primary workspace (System → Settings → Microsoft Sentinel).
6. **Portal, by hand:** in Table management, turn on the lake tier for the test tables, then wait 90 to 120 minutes ([G5](../../GOTCHAS.md)).

## Result

Steps 1 to 4 done. Steps 5 and 6 are pending.

The data lake no longer needs a separate onboarding. Since September 2026, onboarding Sentinel and connecting the
workspace to the Defender portal is enough, and the lake tier is turned on per table in Table management
([what's new](https://learn.microsoft.com/azure/sentinel/whats-new)). The Sentinel MCP page still says to onboard to
"the data lake" ([get started](https://learn.microsoft.com/azure/sentinel/datalake/sentinel-mcp-get-started)).
Experiment 01 checks first whether the MCP tools work with the built-in lake tier.
