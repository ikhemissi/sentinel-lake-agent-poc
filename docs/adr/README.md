# Architecture decision records

One file per decision that is hard to reverse, `ADR-NNNN-<slug>.md`. An accepted ADR is not edited: a new one
supersedes it. Every product assumption is marked **confirmed** (stated in current documentation, linked),
**assumed** (inferred, to be checked by an experiment) or **unknown** (not found; may block).

| ADR | Decision | Status |
|---|---|---|
| [0001](ADR-0001-mcp-or-api.md) | Analytics tier through the Log Analytics query API; lake through Graph advanced hunting (app-only) and the Sentinel MCP Triage collection (delegated, comparison), all behind one tool interface. Revised 2026-12-10: Data exploration and the lake KQL API answer `TenantNotFound` for integrated-onboarding tenants | proposed |
| [0002](ADR-0002-authentication.md) | App-only: the hosted agent's own Entra agent identity (Agent ID) for every call; no user token, no secret. Revised 2026-12-10: lake through Graph `ThreatHunting.Read.All`; the Sentinel MCP app has no app roles | proposed |
| [0003](ADR-0003-tier-routing.md) | A deterministic tier router in code decides Analytics or lake, logs why, and is unit-tested | proposed |
| [0004](ADR-0004-agent-framework.md) | Microsoft Agent Framework (Python) as a Foundry hosted agent, behind a thin adapter | proposed |
| [0005](ADR-0005-mcp-server.md) | The Sentinel tools behind our own MCP server (official MCP Python SDK on Azure Functions Flex Consumption, Easy Auth); the agent passes its own tokens, the server holds no Sentinel permission | proposed |
| [0006](ADR-0006-entity-mapping-and-guidance.md) | Entity columns read from Sentinel (ASIM tables, column-name patterns, table descriptions), agent overrides checked by the server; investigation guidance in agent skills per incident type; how to expand stays in the MCP server | accepted |
| [0007](ADR-0007-network-isolation.md) | Network isolation: a network security perimeter wherever it fits, a virtual network only where it can't; applied in transition mode around 5 resources, the MCP server public behind Easy Auth | accepted |
