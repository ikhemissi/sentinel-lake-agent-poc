# 05 — The Sentinel tools behind our own MCP server

**Date:** 2026-12-11 · **Answers:** Q2.1 · **Versions:** MCP Python SDK 2.3.0 (`MCPServer`), Microsoft Agent Framework
1.27.0 (`MCPStreamableHTTPTool`), agent-framework-foundry-hosting 1.0.0b261208, Azure Functions Flex Consumption (Python
3.13, host 4.1055), azurerm 4.81, azapi 2.x, azd 1.40.0, model gpt-6-luna (Data Zone Standard, 50k tokens per minute)

## Goal

Move the agent's three tools (`list_tables`, `run_query`, `expand_to_lake`) behind our own MCP server, so that any MCP
client can use them, without changing who holds the Sentinel permissions ([ADR-0005](../adr/ADR-0005-mcp-server.md)):
the agent passes its own tokens and the server holds none. Confirmed if the deployed agent answers the benchmark through
the server, with the same routing, one trace per run, and an overhead that is small against the queries.

## Setup

- Before: the agent of [experiment 04](04-benchmark.md) ran the tools in its own process.
- Server: `services/mcp-server/mcp_server.py`, stateless streamable HTTP at `/mcp`, started by the Functions custom handler
  (`services/mcp-server/host.json`, profile `mcp-custom-handler`), same `sentinel_agent` package as before (renamed `sentinel_tools` on 2026-12-14).
- Infrastructure ([infra/mcp-server.tf](../../infra/mcp-server.tf)): the shared `function-app-flex` and `storage-account`
  modules (azapi, user-assigned identity, no storage keys), an app registration with the app role `Investigate` and
  *assignment required*, Easy Auth v2 (`authsettingsV2`) with the allowed audiences and client applications.
- Agent ([services/agent/investigator.py](../../services/agent/investigator.py)): one `MCPStreamableHTTPTool`; a `header_provider` sends a token
  for the server and the agent identity's Azure Resource Manager, Log Analytics and Graph tokens. Its postdeploy hook
  assigns it the server's app role and adds its client id to the allowed applications.

## Steps

1. `azd provision --preview`, then `azd provision`: 17 resources added, nothing changed or destroyed.
2. `azd deploy sentinel-mcp-server`; without a token the server answers 401.
3. Smoke test as the deployer (`scripts/checks/check_mcp_server.py`): tools listed, `list_tables` and `run_query` answered
   (`tier=analytics reason=analytics_first`); `expand_to_lake` got 403 from Graph: a user token from Azure CLI has no
   `ThreatHunting.Read.All` (G23), as expected.
4. Fixes on the way: Easy Auth answered 403 to valid tokens until the client ids were listed (G30); the custom handler
   didn't find the packages until `PYTHONPATH` was set (G31); `authsettingsV2` needs `azapi_update_resource` (G33); the
   agent failed at run time on `cannot import name 'Client' from 'mcp'` until the hosting package and the MCP SDK were
   upgraded together (G32).
5. `azd deploy sentinel-investigator` (version 13), then the reference question, then the benchmark
   (`eval/run_benchmark.py`, 6 questions × 3 runs, one after the other) and `eval/build_report.py 20261211T1835Z`.
6. Overhead per tool call from the traces: the agent's `execute_tool` span against the server's `tools/call` span.

## Result

**The agent works through the server.** Reference question: same evidence as before (command line from the Analytics
tier, script and network evidence from the lake), 136 s on a cold start. One trace per run covers the agent, its model
calls, the MCP calls, the server's tool spans, the `sentinel.query` spans and the Log Analytics and Graph calls: Agent
Framework puts the trace context in the MCP request's `_meta`, and the MCP SDK 2.x server continues it by default (G34).

**Benchmark** ([REPORT-20261211T1835Z](../../eval/results/REPORT-20261211T1835Z.md)), median (min–max), compared with the
in-process tools of [experiment 04](04-benchmark.md) ([REPORT-20261211T1003Z](../../eval/results/REPORT-20261211T1003Z.md)):

| Question | End to end (s), MCP server | End to end (s), in process | Lake queries, MCP server | Model cost (USD), MCP server |
|---|---|---|---|---|
| Q1-reference | 138 (132–139) | 116 (116–134) | 19 (16–20) | 0.0038 |
| Q2-open-incidents | 31 (24–38) | 34 (17–48) | 0 | 0.0010 |
| Q3-host-processes | 127 (112–195) | 79 (55–101) | 16 (6–16) | 0.0040 |
| Q4-destination | 124 (108–129) | 96 (62–99) | 16 (12–16) | 0.0035 |
| Q5-user-activity | 161 (119–167) | 172 (168–176), 1 of 3 failed | 21 (13–50) | 0.0059 |
| Q6-cross-source | 164 (156–171) | 224 (172–233) | 17 (12–18) | 0.0077 |

18 of 18 runs completed (17 of 18 in experiment 04). The differences per question are within the spread between runs
and the model's choices (Q3 expanded to the lake in every run this time); the overhead below is the part the server adds.

**Overhead per tool call** (18 runs, 292 calls):

| Tool | Calls | Server time per call (mean) | Added by the MCP hop (mean) | Agent-side MCP call p50 / p95 |
|---|---|---|---|---|
| `list_tables` | 79 | 0.2 s | 1.0 s | 0.06 s / 10.8 s |
| `run_query` | 152 | 1.1 s | 0.4 s | 0.46 s / 9.4 s |
| `expand_to_lake` | 61 | 24.7 s | 1.1 s | 22.6 s / 55.6 s |

The median hop is about 60 ms; the mean is pulled up by cold starts: the Functions host started **27 times on 27
instances** during the 45 minutes of runs, and each new instance took 8 to 11 s for its first request (`initialize`
8.2 s, `server/discover` and `tools/list` p95 about 9–10 s) and reloaded the table catalogue (36 loads). Flex Consumption
scaled out and in between runs instead of keeping one warm instance.

## Conclusion

Q2.1: **yes.** The tools run behind our own MCP server on Azure Functions; the agent keeps its identity and permissions
and passes its own tokens, so every Sentinel query is still made as the agent identity, and the server needs no
Sentinel role. Routing, traces and the benchmark are unchanged. The hop costs about 60 ms per call when the server is
warm; cold starts of Flex instances add 8 to 11 s to some calls, about 12 s per investigation on average here (207 s over 18 runs). One
always-ready instance would remove most of them, at a standing cost (not tested). The work it took is mostly
configuration: Easy Auth client applications, the custom handler's package path, and matching Agent Framework, hosting
and MCP SDK versions.

Not shown: the server with several callers at once (Q2.4), or another MCP client than the agent (VS Code would need the
server's protected resource metadata and a client id in the allowed applications).
