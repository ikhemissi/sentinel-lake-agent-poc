# ADR-0002 — App-only: the hosted agent's own Entra identity, least-privilege roles

**Status:** proposed · **Date:** 2026-12-08

## Context

Only a service principal or a managed identity may be used: no On-Behalf-Of, no user token, no secret in code
([PRD](../PRD.md) R1). The roles must be the smallest that work, with no Owner or Contributor at run time (R6).

| # | Assumption | Status | Evidence |
|---|---|---|---|
| B1 | Each Foundry hosted agent gets its own Entra identity (agent identity) at deployment, used for model calls, tools and downstream Azure services; without a user token, the agent acts with its own identity | confirmed | [Hosted agents](https://learn.microsoft.com/azure/foundry/agents/concepts/hosted-agents) |
| B2 | Sentinel MCP tools may be used by "users, managed identities, or service principals" with at least Security Reader (or Security Operator, Security Administrator) | confirmed (prerelease) | [Data exploration collection](https://learn.microsoft.com/azure/sentinel/datalake/sentinel-mcp-data-exploration-tool) |
| B3 | The token audience for the built-in Sentinel MCP collections | unknown; the only documented value, `4500ebfb-89b6-4b14-a480-7f749797bfcd/.default` (Sentinel Platform Services), comes with the delegated permission `SentinelPlatform.DelegatedAccess` | [Sentinel MCP in Foundry](https://learn.microsoft.com/azure/sentinel/datalake/sentinel-mcp-use-tool-azure-ai-foundry) |
| B4 | The Sentinel MCP server accepts an app-only token (client credentials, managed identity or agent identity) | **unknown — blocking** | — |
| B5 | Foundry MCP connections support `project-managed-identity` and `agentic-identity` authentication with an audience | confirmed | [MCP tools in Foundry](https://learn.microsoft.com/azure/foundry/agents/how-to/tools/model-context-protocol) |
| B6 | For the lake KQL REST API with a service principal, "Entra ID roles and Defender XDR unified RBAC roles aren't supported"; which role works instead is not stated | confirmed / unknown | [Lake KQL query API](https://learn.microsoft.com/azure/sentinel/datalake/kql-queries-api) |
| B7 | The Log Analytics query API needs a read role on the workspace (the example uses Reader); role changes take minutes to apply | confirmed | [Access the API](https://learn.microsoft.com/azure/azure-monitor/logs/api/access-api) |
| B8 | Hosted-agent telemetry to Application Insights needs Monitoring Metrics Publisher for the agent identity | confirmed | [Hosted agent tracing](https://learn.microsoft.com/azure/foundry/observability/quickstarts/quickstart-tracing-hosted-agent) |

## Decision

Every Sentinel, Log Analytics and model call at run time uses the **hosted agent's own identity** (B1), acquired with
`DefaultAzureCredential` inside the container. No secret exists anywhere; no user token reaches the tools.

Roles of the agent identity (to be confirmed by experiment 01):

| Target | Role | Scope | Status |
|---|---|---|---|
| Sentinel MCP (lake) | Security Reader (Entra directory role) | Tenant | confirmed by B2; acceptance unknown (B4) |
| Log Analytics query API (Analytics tier) | Log Analytics Reader | The Sentinel workspace | assumed (B7 names Reader; Log Analytics Reader is the narrower data-read role) |
| Lake KQL REST API (fallback only) | The workspace's Azure read role (Log Analytics Reader) | The Sentinel workspace | unknown (B6) |
| Foundry model | Azure AI User | The Foundry project | assumed |
| Application Insights | Monitoring Metrics Publisher | The Application Insights resource | confirmed (B8) |

Before the agent exists, experiment 01 checks B4 with a **user-assigned managed identity** on a small Azure-hosted
probe (a Container Apps job), with the same roles. That keeps the test app-only without creating a secret.

## Why hard to reverse

The identity model decides the tenant-level role assignments (Security Reader is an Entra directory role, assigned by
a Privileged Role Administrator), the Foundry connection type and the fallback path. Changing it means new consents, new
role assignments and re-running every measurement.

## Consequences

- Assigning an Entra directory role needs a tenant administrator: a prerequisite to check with the tenant used.
- If B4 is refused, the lake path switches to the REST fallback ([ADR-0001](ADR-0001-mcp-or-api.md)) and the refusal is
  recorded as a blocking gotcha, with the exact error.
- Local runs (unit tests, the benchmark driver) never call Sentinel with a user token; they use fakes, or call the
  deployed agent, which uses its own identity.

## Alternatives

| Option | Why not |
|---|---|
| OAuth identity passthrough (Foundry custom collection) | Delegated user flow with consent: excluded by R1 |
| Service principal with a client secret | A secret to store and rotate; a managed identity or the agent identity does the same without one |
| Project managed identity for tools | Foundry uses it for the platform (for example image pulls); the agent identity is the documented run-time identity (B1) |
