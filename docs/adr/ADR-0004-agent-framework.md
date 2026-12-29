# ADR-0004 — Microsoft Agent Framework as a Foundry hosted agent, behind a thin adapter

**Status:** proposed · **Date:** 2026-12-08

## Context

The agent runs in Microsoft Foundry, uses Microsoft Agent Framework in Python, and must keep the framework replaceable
because the customer has not chosen theirs ([PRD](../PRD.md) R2, R3). Every run, model call and tool call is traced in
Application Insights (R4).

| # | Assumption | Status | Evidence |
|---|---|---|---|
| D1 | Packages `agent-framework`, `agent-framework-foundry-hosting`, `azure-identity`; Python 3.11 or later; `ResponsesHostServer(agent).run()` serves `/responses` on port 8088 | confirmed; **revised 2026-12-29:** from Agent Framework 1.28 the Responses host ships in `agent-framework-foundry-hosting-responses` (imported from `agent_framework.foundry`), its agent factory receives the request, and the AgentServer SDK's own telemetry set-up is switched off through `agent_server_kwargs` | [Framework hosted agents](https://learn.microsoft.com/azure/foundry/how-to/develop/framework-hosted-agents), [hosting migration guide](https://github.com/microsoft/agent-framework/blob/6d73938f84f1e5ad0fee6fa404bee2e3956fdd35/python/packages/foundry_hosting/MIGRATION.md), [experiment 12](../experiments/12-long-responses-and-upgrade.md) |
| D2 | Foundry Agent Service is GA; the GA or preview status of hosted agents is not stated on the pages read | confirmed / unknown | [Limits, quotas and regions](https://learn.microsoft.com/azure/foundry/agents/concepts/limits-quotas-regions) |
| D3 | The hosting libraries bundle OpenTelemetry; the platform injects `APPLICATIONINSIGHTS_CONNECTION_STRING`; framework spans are children of the hosting spans | confirmed | [Hosted agent telemetry](https://learn.microsoft.com/azure/foundry/agents/how-to/configure-hosted-agent-telemetry) |
| D4 | Hosted agents are available in an EU region that also has the Sentinel data lake (France Central, Sweden Central, …) | unknown (the region list is for Agent Service in general) | [Limits, quotas and regions](https://learn.microsoft.com/azure/foundry/agents/concepts/limits-quotas-regions), [Sentinel geographies](https://learn.microsoft.com/azure/sentinel/geographical-availability-data-residency) |

## Decision

- The agent is a Microsoft Agent Framework agent, served with `agent-framework-foundry-hosting` as a Foundry hosted
  agent (D1), deployed by `azd`.
- **Thin adapter:** the domain code (`src/` tools, router, telemetry) knows nothing about the framework. One module,
  `src/agent/framework_adapter.py`, turns plain typed Python functions into framework tools and starts the server.
  Replacing the framework means rewriting that module only.
- The tools call Sentinel and Log Analytics **from the agent's code** with the agent identity, instead of a Foundry
  MCP connection or toolbox, so that the router sits between the model and every query
  ([ADR-0003](ADR-0003-tier-routing.md)) and each call is measured the same way.
- Our own spans (tool call, route decision, query) add the custom dimensions on top of the bundled telemetry (D3).

## Why hard to reverse

The hosting model decides the deployment, the identity ([ADR-0002](ADR-0002-authentication.md)) and the telemetry
pipeline. The adapter keeps the domain code portable, but moving away from hosted agents would change all three.

## Consequences

- One deployment unit (a container) holds the agent, the tools and the router.
- A Foundry MCP connection is not used at run time. Whether the catalog entry "Microsoft Sentinel – Data
  exploration" works app-only is noted as an open question, not tested.
- D4 is checked before provisioning (step 2); the region is chosen where both the Sentinel data lake and hosted
  agents are available, `francecentral` first.

## Alternatives

| Option | Why not |
|---|---|
| Foundry prompt agent with an MCP connection | The routing would live in the prompt (excluded by O2); tool calls are not measurable per tier |
| Agent Framework run outside Foundry (Container Apps) | The customer asked for an agent hosted in Foundry |
| Semantic Kernel or LangGraph | The brief names Microsoft Agent Framework; the adapter keeps them possible later |
