# ADR-0002 — App-only: the hosted agent's own Entra identity, least-privilege roles

**Status:** proposed (revised 2026-12-10 with [ADR-0001](ADR-0001-mcp-or-api.md)) · **Date:** 2026-12-08

## Context

Only a service principal or a managed identity may be used: no On-Behalf-Of, no user token, no secret in code
([PRD](../PRD.md) R1). The roles must be the smallest that work, with no Owner or Contributor at run time (R6).

| # | Assumption | Status | Evidence |
|---|---|---|---|
| B1 | Each Foundry hosted agent gets its own Entra identity (agent identity) at deployment, used for model calls, tools and downstream Azure services; without a user token, the agent acts with its own identity | confirmed | [Hosted agents](https://learn.microsoft.com/azure/foundry/agents/concepts/hosted-agents) |
| B2 | Sentinel MCP tools may be used by "users, managed identities, or service principals" with at least Security Reader | confirmed (prerelease) for the Data exploration collection, which integrated-onboarding tenants can't use ([ADR-0001](ADR-0001-mcp-or-api.md) A1) | [Data exploration collection](https://learn.microsoft.com/azure/sentinel/datalake/sentinel-mcp-data-exploration-tool) |
| B3 | The token audience for the Sentinel MCP collections | confirmed: `4500ebfb-89b6-4b14-a480-7f749797bfcd/.default` (Sentinel Platform Services), for the Data exploration collection. **Corrected 2026-12-31:** the Triage collection takes tokens for *Microsoft Defender Mcp*, scope `https://sentinel.microsoft.com/mcp/triage/MCP.Read.All`. The resource app exposes **one delegated scope**, `SentinelPlatform.DelegatedAccess`, and **no app roles** | [Experiment 00](../experiments/00-environment.md) step 17 |
| B4 | The Sentinel MCP Triage collection accepts an app-only token | **open** (corrected 2026-12-31): the 401 answers were for tokens of another audience | [Experiment 01](../experiments/01-app-only-lake-access.md#correction-2026-12-31) |
| B5 | Foundry MCP connections support `project-managed-identity` and `agentic-identity` authentication with an audience | confirmed | [MCP tools in Foundry](https://learn.microsoft.com/azure/foundry/agents/how-to/tools/model-context-protocol) |
| B6 | Lake KQL REST API | not usable: 404 `TenantNotFound` for integrated-onboarding tenants | [Experiment 00](../experiments/00-environment.md) step 12 |
| B7 | The Log Analytics query API needs a read role on the workspace (the example uses Reader); role changes take minutes to apply | confirmed | [Access the API](https://learn.microsoft.com/azure/azure-monitor/logs/api/access-api) |
| B9 | The agent identity is a special service principal under an agent identity blueprint; Foundry creates it with no permissions, and its tokens come from the blueprint's federated credential (no secret). A hosted agent cannot be given a managed identity of our choice | confirmed / assumed (the last part: only the agent identity is documented) | [Agent identity](https://learn.microsoft.com/azure/foundry/agents/concepts/agent-identity) |
| B10 | Entra Agent ID blocks highly privileged directory roles for agents; reader roles, including Security Reader, can be assigned | confirmed | [Authorization in Entra Agent ID](https://learn.microsoft.com/entra/agent-id/authorization-agent-id) |
| B11 | Conditional Access can target agent identities specifically (block all, allow some, block risky) | confirmed | [Manage agent identities](https://learn.microsoft.com/entra/agent-id/manage-agent-identities-admin) |
| B12 | Microsoft Graph advanced hunting (`POST /security/runHuntingQuery`) supports the application permission `ThreatHunting.Read.All`; granting it needs admin consent | **confirmed and tested**: an app registration with it reads lake-only rows app-only | [runHuntingQuery](https://learn.microsoft.com/graph/api/security-security-runhuntingquery), [experiment 01](../experiments/01-app-only-lake-access.md) |
| B13 | A Microsoft Graph application permission can be granted to a Foundry agent identity | **confirmed**: `ThreatHunting.Read.All` assigned to the agent identity (type `agentIdentity`) and used by the deployed agent to read lake-only rows | [Experiment 01](../experiments/01-app-only-lake-access.md) |
| B8 | Hosted-agent telemetry to Application Insights needs Monitoring Metrics Publisher for the agent identity | confirmed | [Hosted agent tracing](https://learn.microsoft.com/azure/foundry/observability/quickstarts/quickstart-tracing-hosted-agent) |

## Decision

Every Sentinel, Log Analytics and model call at run time uses the **hosted agent's own identity** (B1), acquired with
`DefaultAzureCredential` inside the container. No secret exists anywhere; no user token reaches the tools.

Roles of the agent identity (to be confirmed by experiment 01):

| Target | Role | Scope | Status |
|---|---|---|---|
| Lake (app-only) | Microsoft Graph `ThreatHunting.Read.All` (application permission, admin consent) | Tenant | documented for apps (B12); for agent identities unknown (B13) |
| Sentinel MCP Triage (comparison) | Delegated `MCP.Read.All` of Microsoft Defender Mcp for the signed-in analyst; app-only open (B4) | Tenant | to be tested |
| Log Analytics query API (Analytics tier) | Log Analytics Reader | The Sentinel workspace | assumed (B7 names Reader; Log Analytics Reader is the narrower data-read role) |
| Foundry model | Azure AI User | The Foundry project | assumed |
| Application Insights | Monitoring Metrics Publisher | The Application Insights resource | confirmed (B8) |

Experiment 01 checks B4 and B13 with the **real identity type**: a minimal hosted agent (no model call needed) whose
code calls Triage `RunAdvancedHuntingQuery` and Graph `runHuntingQuery` with its own agent identity, and records the
token's audience and roles and the response or error. A managed identity on another host would not prove it: the agent identity gets its tokens
through the blueprint (B9) and Conditional Access can treat agents differently (B11).

## Why hard to reverse

The identity model decides the tenant-level role assignments (Security Reader is an Entra directory role, assigned by
a Privileged Role Administrator), the Foundry connection type and the fallback path. Changing it means new consents, new
role assignments and re-running every measurement.

## Consequences

- Assigning an Entra directory role needs a tenant administrator (Privileged Role Administrator or Global
  Administrator): a prerequisite to check with the tenant used.
- The agent identity exists only once the agent is deployed, so its role assignments are a post-deployment step
  (azd `postdeploy` hook), not Terraform at provision time.
- Each new agent (or a re-created one) has a new identity, and its roles must be assigned again.
- If B4 is refused, the agent reaches the lake through Graph advanced hunting ([ADR-0001](ADR-0001-mcp-or-api.md)), and the
  refusal is recorded as a blocking gotcha, with the exact error. If B13 is refused too, the app-only lake path is
  blocked: the report says so, and the owner decides whether to relax R1.
- The MCP comparison uses the analyst's delegated token (VS Code or a client allowed to request
  `SentinelPlatform.DelegatedAccess`); the Azure CLI isn't pre-authorized for it (AADSTS65002).
- Local runs (unit tests, the benchmark driver) never call Sentinel with a user token; they use fakes, or call the
  deployed agent, which uses its own identity.

## Alternatives

| Option | Why not |
|---|---|
| OAuth identity passthrough (Foundry custom collection) | Delegated user flow with consent: excluded by R1 |
| Service principal with a client secret | A secret to store and rotate; a managed identity or the agent identity does the same without one |
| A user-assigned managed identity for the agent | Not available for hosted agents (B9); a test with one would not prove the agent identity works |
| Project managed identity for tools | Foundry uses it for the platform (for example image pulls); the agent identity is the documented run-time identity (B1) |
