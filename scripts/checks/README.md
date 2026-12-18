# Checks: smoke tests of the query clients and the MCP server, and the lake-cost query sets

Scripts that call the deployed pieces directly, outside the agent, to check them or to measure them.

| Script | What it checks | Identity |
|---|---|---|
| [check_query_tools.py](check_query_tools.py) | One query (`QUERY_TABLE`, `QUERY_KQL`, `QUERY_DAYS`) through the router, the Log Analytics API and Graph advanced hunting: route, rows, bytes, latency | signed-in user, or `QUERY_IDENTITY=hunting-test` |
| [check_mcp_server.py](check_mcp_server.py) | The deployed MCP server: tools listed, `list_tables`, `run_query`, `expand_to_lake`, passing the caller's tokens as the agent does | signed-in user (lake calls answer 403 for a user token, G23) |
| [run_lake_cost_queries.py](run_lake_cost_queries.py) | One day's fixed lake query set (`QUERY_SET=full-scan` or `last-6h`) for experiment 08; one set per UTC day, nothing else on the lake that day | `QUERY_IDENTITY=hunting-test` |

[query_identity.py](query_identity.py) picks the identity: the Azure CLI user, or the hunting test app
(`infra/hunting-test-app.tf`), which holds the agent's permissions app-only; its secret is read from Key Vault and never
printed. The test app was removed on 2026-12-18: to use `QUERY_IDENTITY=hunting-test` again, restore
`infra/hunting-test-app.tf` from git history (commit 5cddd69) and run `azd provision`.

## Why it is built this way

A user token can't call Graph advanced hunting (G23), so lake checks need an identity with the agent's permissions;
the agent identity itself can't be used from a laptop. The scripts reuse `sentinel_tools` from the MCP server, so they
check the same clients the server runs.

## Run

```bash
azd env get-values > .env
PYTHONPATH=services/mcp-server:scripts/checks uv run python scripts/checks/check_mcp_server.py
QUERY_IDENTITY=hunting-test QUERY_TABLE=InfobloxDns_CL QUERY_DAYS=1 \
  PYTHONPATH=services/mcp-server:scripts/checks uv run python scripts/checks/check_query_tools.py
```
