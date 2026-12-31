# MCP server: the Sentinel investigation tools

A self-hosted **MCP server** (official MCP Python SDK 2.x, stateless streamable HTTP at `/mcp`) on **Azure Functions
Flex Consumption**. It exposes three tools and decides, in code, where each query runs and how much the lake is read.
It holds **no Sentinel permission**: each call carries the caller's own tokens.

## Tools

| Tool | What it does |
|---|---|
| `list_tables` | Tables whose name contains a text, with tier, retentions and description |
| `run_query` | Runs the caller's KQL on one table; the **tier router** decides Analytics or lake (or splits at the retention boundary) and says why; returns rows with the table's and the columns' descriptions |
| `expand_to_lake` | For a host, IP, user or domain: finds every lake-only table with a column for it (from the table's own schema), counts hits in **one** query, then reads at most 5 tables × 20 rows |

## Why it is built this way

| Choice | Why | Record |
|---|---|---|
| Routing in code, not in the prompt | Testable, logged, measurable | [ADR-0003](../../docs/adr/ADR-0003-tier-routing.md) |
| Analytics through the Log Analytics query API; lake through Graph advanced hunting | Graph advanced hunting accepts the agent identity; app-only access to the Sentinel MCP server was not shown | [ADR-0001](../../docs/adr/ADR-0001-mcp-or-api.md), [experiment 01](../../docs/experiments/01-app-only-lake-access.md) |
| Pass-through identity: the caller's ARM, Log Analytics and Graph tokens in `x-sentinel-*-token` headers | Every query is made as the caller; the server has no standing access | [ADR-0005](../../docs/adr/ADR-0005-mcp-server.md) |
| Entity columns detected from each table's schema (ASIM names, then name patterns); facts from table and column descriptions | New vendor tables need no code or config change | [ADR-0006](../../docs/adr/ADR-0006-entity-mapping-and-guidance.md), [experiment 06](../../docs/experiments/06-entity-mapping-tests.md) |
| Count first, then at most 5 × 20 rows; searched values limited to plain names and addresses | Lake queries are slow and billed per GB analyzed; model text never reaches KQL unchecked | G6, G27 |
| Functions custom handler (`host.json`, `mcp-custom-handler`), Easy Auth v2 with an app role | Microsoft's self-hosted MCP pattern; only assigned callers get a token | [experiment 05](../../docs/experiments/05-mcp-server.md), G30, G31 |

## Files

| File | Role |
|---|---|
| [mcp_server.py](mcp_server.py) | The MCP app: tools, caller tokens, table catalogue cache (10 minutes per instance), telemetry |
| [host.json](host.json) | Starts `mcp_server.py` as the Functions custom handler |
| [sentinel_tools/](sentinel_tools) | The framework-free library, also used by the scripts and the benchmark |
| [requirements.txt](requirements.txt) | What the remote build installs |
| [tests/](tests) | Router, query clients, expansion, entity detection (with 15 real table schemas in `fixtures/`), the MCP app over HTTP in process |

`sentinel_tools/`:

| Module | Role |
|---|---|
| `tier_router.py` | Analytics or lake for a query, with the reason |
| `table_catalog.py` | The table list: plan, retentions, columns, descriptions |
| `query_tools.py` | The two clients: Log Analytics query API, Graph `runHuntingQuery` (always with a time range, G22) |
| `investigation.py` | The three tools as plain Python: results cut for the model, one `sentinel.query` span per query |
| `lake_expansion.py`, `entity_columns.py` | Which lake tables and columns an expansion searches, and its queries |
| `pass_through.py` | The token header names (the contract with callers, checked in `tests/contracts`) |
| `http_client.py`, `query.py` | JSON over HTTPS with timing; the shared types |

## Settings (app settings, `infra/mcp-server.tf`)

`SENTINEL_WORKSPACE_ID`, `SENTINEL_WORKSPACE_CUSTOMER_ID`, `APPLICATIONINSIGHTS_CONNECTION_STRING`, `AZURE_CLIENT_ID`
(the server's own identity, for telemetry only), `PYTHONPATH` (the packages of the remote build, G31).

## Deploy, test, try

```bash
bash scripts/check.sh                                           # from the repository root
AZD_CONFIG_DIR=… azd deploy sentinel-mcp-server                 # foreground (G25)
PYTHONPATH=services/mcp-server:scripts/checks uv run python scripts/checks/check_mcp_server.py   # as the deployer
```

Callers need the app role `Investigate` on the server's app registration and their client id in Easy Auth's allowed
applications (`infra/mcp-server.tf`; the agent's postdeploy hook does both for the agent).
