# ADR-0005 — The Sentinel tools behind an MCP server on Azure Functions, with the agent's own tokens passed through

**Status:** proposed · **Date:** 2026-12-11

## Context

The agent's Sentinel tools (`list_tables`, `run_query` with the tier router, `expand_to_lake`) run inside the hosted
agent today ([ADR-0004](ADR-0004-agent-framework.md)). The owner wants them grouped behind an MCP server, so that other
agents and clients can reuse them, with these choices (2026-12-11): hosted on **Azure Functions**; **pass-through**
identity: the agent keeps its Sentinel permissions and passes its own tokens, the server holds none.

| # | Assumption | Status | Evidence |
|---|---|---|---|
| E1 | Azure Functions hosts MCP servers built with the official MCP SDKs ("self-hosted", custom handler), stateless streamable HTTP, Flex Consumption plan only; public preview | confirmed | [Self-hosted MCP servers](https://learn.microsoft.com/azure/azure-functions/self-hosted-mcp-servers) |
| E2 | With the `mcp-custom-handler` profile the Functions host forwards the **whole request, headers included**, to the server (`enableProxying`) | confirmed | same page |
| E3 | Built-in App Service authentication with Microsoft Entra validates bearer tokens (audience, allowed applications) before the request reaches the server | confirmed | same page, [MCP server authorization](https://learn.microsoft.com/azure/app-service/configure-authentication-mcp) |
| E4 | Flex Consumption with Python 3.12–3.15 is offered in francecentral | confirmed | `az functionapp list-flexconsumption-runtimes`, 2026-12-11 |
| E5 | Agent Framework's MCP client sets per-call headers (`header_provider`); an MCP SDK tool reads the HTTP request (`Context.request_context.request`) | confirmed | Agent Framework core 1.27, MCP SDK 1.30 signatures |
| E6 | Trace context reaches the server, so the server's query spans join the agent's trace | confirmed | Agent Framework sends it in the MCP request `_meta`; mcp 2.x continues it by default. One trace from agent to Graph, experiment 05 |

## Decision

- **Server:** `services/mcp-server/mcp_server.py`, `MCPServer` from the official MCP Python SDK 2.x (formerly FastMCP), stateless streamable HTTP at `/mcp`, deployed as a
  self-hosted MCP server on a Flex Consumption function app (Python). It exposes the same three tools, built from the same
  `sentinel_agent` package (now `sentinel_tools`): routing and lake expansion stay in code. The function app comes from the shared
  `function-app-flex` module (azapi, user-assigned identity, host storage and code package through that identity, no
  storage keys), because azurerm's Flex Consumption resource adds a key-based storage connection string that overrides
  identity-based host storage ([azurerm issue #29149](https://github.com/hashicorp/terraform-provider-azurerm/issues/29149)).
- **Inbound authentication:** built-in authentication (Entra). The server has its own app registration with an app role;
  the app requires assignment, so only assigned principals (the agent identity, the test app, the deployer through the
  Azure CLI) can get a token for it.
- **Pass-through:** with each call the agent sends three tokens of **its own identity** in headers: Azure Resource
  Manager (table catalogue), Log Analytics (Analytics tier), Microsoft Graph (lake). The server uses them for that call
  only and never stores them. The server's managed identity has no Sentinel role; it only reads its deployment storage
  and publishes telemetry.
- **Agent:** keeps its roles ([ADR-0002](ADR-0002-authentication.md)); its in-process tools are replaced by one MCP tool
  pointing at the server.

## Why hard to reverse

The identity model decides who holds the tenant-wide `ThreatHunting.Read.All` permission and what a compromise of the
server exposes. Pass-through keeps every query attributable to the calling agent and the server without standing
access; moving the permissions to the server later means new grants and a new audit story.

## Consequences

- Four tokens per call (server audience, ARM, Log Analytics, Graph), all from the agent identity; tokens live about an
  hour and are fetched per call through the agent's credential cache.
- A stolen request exposes the caller's tokens to the server: the server must be ours, HTTPS only, and must not log headers.
- The server's spans need the caller's trace context (E6) for the benchmark to keep counting queries per tier.
- Shared code (revised 2026-12-14): the agent and the server are now deployed from their own folders
  (`services/agent`, `services/mcp-server`); the agent keeps its own copy of the token header names, and
  `tests/contracts` checks that both match. Before: the agent and the server were deployed from the same `src/` folder (one `requirements.txt`; the agent
  needs the MCP client, the server the MCP server, both in the `mcp` package).

## Alternatives

| Option | Why not |
|---|---|
| Server's managed identity holds the Sentinel permissions | Offered as default; the owner chose pass-through so the server holds no standing access |
| Container Apps | Offered as default; the owner chose Azure Functions |
| Functions MCP extension (`mcpToolTrigger`) | Pass-through needs the request headers; the self-hosted model forwards them as is (E2) |
| On-Behalf-Of flow | Needs a user token; the agent has none ([ADR-0002](ADR-0002-authentication.md)) |
