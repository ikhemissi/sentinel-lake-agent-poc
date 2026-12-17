# ADR-0007 — Network isolation: a network security perimeter first, VNet injection only if required

**Status:** accepted (owner, 2026-12-14: "use NSP instead of VNets whenever adapted for the situation"); tests I1–I3 pending · **Date:** 2026-12-14

## Context

Every part of the POC is reached over its public endpoint today, protected by Entra ID: Key Vault (RBAC, public access
on), the Foundry account (key auth off), the MCP server's function app (Easy Auth with an app role), its storage (shared
keys off), the SIEM and telemetry workspaces, Application Insights. Q2.5 asks which parts can be reached privately and
which stay public. The hosted agent and the analyst are outside any virtual network, and so is the deployer's laptop.

| # | Fact | Status | Evidence |
|---|---|---|---|
| N1 | Hosted agents reach private resources only through Foundry **virtual network injection** (subnet delegated to `Microsoft.App/environments`, /27); it needs bring-your-own Storage, Cosmos DB and Foundry IQ (AI Search) | confirmed | [Private networking for Agent Service](https://learn.microsoft.com/azure/foundry/agents/how-to/virtual-networks) |
| N2 | Outbound VNet injection can't be added to an existing Foundry resource: a new resource is needed (new project, new agent identity, new grants) | confirmed | [Configure private link for Foundry](https://learn.microsoft.com/azure/foundry/how-to/configure-private-link) |
| N3 | Deploying to a private Foundry or a private function storage needs a machine in the network (runner, jumpbox) | confirmed | N1 page; earlier projects: a private registry rejected remote builds from outside the network |
| N4 | Flex Consumption supports inbound private endpoints and outbound VNet integration | confirmed | [Functions networking options](https://learn.microsoft.com/azure/azure-functions/functions-networking-options) |
| N5 | A **network security perimeter** (NSP) covers Key Vault, Storage, Log Analytics workspaces and Application Insights, and Foundry (`AIServices`), all generally available; function apps aren't covered | confirmed | [NSP concepts](https://learn.microsoft.com/azure/private-link/network-security-perimeter-concepts) |
| N6 | In enforced mode, perimeter rules (this subscription; the deployer's IP) decide access whatever `publicNetworkAccess` is; observed working for Key Vault and Flex host storage with no VNet, private endpoint or DNS zone | confirmed (another project, 2026-12) | [NSP concepts](https://learn.microsoft.com/azure/private-link/network-security-perimeter-concepts); observed in an earlier project |
| N7 | Log Analytics queries can go through Azure Monitor Private Link Scope (AMPLS) from a VNet | confirmed | [Azure Monitor private link](https://learn.microsoft.com/azure/azure-monitor/fundamentals/private-link-security) |
| N8 | Microsoft Graph (advanced hunting, the lake path) and Entra ID token endpoints have no private endpoint | assumed (no private link documented) | — |
| N9 | Whether the hosted agent identity, or the MCP server calling with the agent's token, passes an enforced perimeter's subscription rule | unknown | test I1 |
| N10 | Whether a perimeter on the SIEM workspace affects Sentinel's own use of it (analytics rules, mirroring to the lake, Defender portal) | unknown | test I2 |

## Options

| | A. Perimeter (NSP) around the PaaS resources | B. VNet: Foundry injection + private endpoints + AMPLS |
|---|---|---|
| Covers | Key Vault, MCP storage, telemetry workspace and Application Insights; Foundry and the SIEM workspace after tests I1, I2 | Everything except Graph and Entra (N8); agent → MCP server private |
| MCP server function app | Stays public with Easy Auth (not an NSP resource) | Inbound private endpoint, outbound VNet integration |
| Changes | Terraform only; no VNet; deployer keeps working from the laptop (IP rule) | New Foundry account and project, BYO Storage + Cosmos DB + AI Search, VNet, ~8 private endpoints and DNS zones, jumpbox (bastion-on-demand block) for every deployment |
| Standing cost (list price) | none for the perimeter | AI Search Basic $0.101/h (~$74/month) + Cosmos DB + ~8 private endpoints (~$7/month each) + Bastion sessions |
| Effort | ~2 h + tests | ~2–3 days, redeploy and re-run experiments 02–07 |

## Decision

**Rule: a network security perimeter wherever it fits the situation; a virtual network only where a perimeter can't
protect the hop** (a resource type the perimeter doesn't cover, or a policy that requires private endpoints).

**Applied here: A, in transition mode first** ([infra/network-perimeter.tf](../../infra/network-perimeter.tf), applied
2026-12-14 with 5 members: Key Vault, MCP server storage, telemetry workspace, Foundry account, SIEM workspace; rules:
this subscription, the deployer's IP; access logs to the telemetry workspace, table `NSPAccessLogs`): associate every supported resource with a perimeter in *transition* mode (it logs
what enforcement would deny, without denying), run the agent and the scripts on Thursday, read the perimeter's access
logs, then switch to *enforced* the resources whose traffic all matches the rules (test I1, I2). Document B as the
production path when the customer's policy requires private endpoints for every hop; keep the MCP server public with
Easy Auth in A, since the hosted agent's egress is Microsoft-managed and has no address to allow.

## Tests

| # | Test | If it fails |
|---|---|---|
| I1 | Agent run and MCP server calls with Foundry, the telemetry workspace and Application Insights enforced: model calls, telemetry, Log Analytics queries succeed | Keep that resource in transition mode; record which caller was denied |
| I2 | SIEM workspace in transition mode: access logs during an analytics rule run and a lake query; then enforced for a day | Leave the SIEM workspace out of the perimeter |
| I3 | Key Vault and MCP storage enforced: deployer reads, `azd deploy sentinel-mcp-server`, host restart | Add the missing rule |

## First observations (2026-12-14, transition mode)

- The MCP server's checks and a Key Vault read from the laptop kept working.
- `NSPAccessLogs` arrived within 7 minutes: MCP storage calls matched `from-this-subscription` (93), the Key Vault read
  matched `from-the-deployer`, telemetry ingestion from the perimeter's members matched `DefaultAllowWithinPerimeter`
  (78), and 3 calls to the telemetry workspace matched only the resource's own public access (`DefaultAllowAll`):
  enforcement would deny them; their caller is to identify in test I1.

## Test results (2026-12-17)

| Member | Result | Kept as |
|---|---|---|
| Key Vault | Only the deployer's reads (`from-the-deployer`) | **Enforced** |
| MCP server storage | Only the server's identity (`from-this-subscription`) | **Enforced**; the MCP server's checks keep working |
| Foundry account | Enforced: the hosted agent's own calls to its project (`Projects_Wildcard_Get`, conversation history) were denied from 20.199.100.91, and the agent answered HTTP 500 | **Removed**: the agent's egress is Microsoft-managed and covered only by the region-wide `AzureCloud.centralfrance` tag |
| Telemetry workspace | Enforced: the agent's telemetry writes were denied from the same address | **Removed**, same reason |
| SIEM workspace | Transition mode: about 100 queries in 2.5 days from 128.85.179–180.x (Sentinel's own service), covered only by `AzureCloud.eastus2` | **Removed** (test I2: can't be enforced) |

After removing Foundry and the telemetry workspace, the agent answered again (28 s). Members that the hosted agent itself
reaches can't be enforced: for them, only Foundry VNet injection (option B) gives a network boundary.

The XYZ001 analytics rule is being auto-disabled by Sentinel ("insufficient permissions"), first on 2026-12-14 23:12 UTC
and again on 2026-12-17 at 09:11 and 10:54 with none of the workspaces in the perimeter: not caused by the perimeter.
A save through the Azure CLI (Terraform) at 11:51 UTC was auto-disabled again at 12:17; a save in the Defender portal
at 14:44 UTC stayed enabled and raised an incident 5 minutes after a new scenario (GOTCHAS G41).

## Consequences

- No virtual network, private endpoint or DNS zone; nothing changes for deployments from the laptop beyond the IP rule
  (re-read at each plan).
- The agent → MCP server hop and the Graph lake path stay public, protected by Entra ID only; stated as such in the
  findings.
- Microsoft Defender for Storage per-account charges seen in this subscription are a subscription plan, not part of
  this design.
