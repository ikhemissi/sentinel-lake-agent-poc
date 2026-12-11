# Experiment code

One script per experiment when code helps, named after it (`03_call_with_obo.py`). Settings come from `.env` (git-ignored) or the environment; identities from `DefaultAzureCredential` (your Azure CLI sign-in locally).

| Script | Experiment | Purpose |
|---|---|---|
| [00_send_lake_probe.py](00_send_lake_probe.py) | [00](../docs/experiments/00-environment.md) step 19 | Sends 5 rows to the lake-only table `LakeProbe_CL`; needs `azd env get-values > .env` first |
| [04_load_network_sessions.py](04_load_network_sessions.py) | Lake data, stage 1 | Firewall and network sessions (lake only) for the latest XYZ001 scenario, plus 24 h of ordinary traffic |
| [05_load_security_sources.py](05_load_security_sources.py) | Lake data, stage 2 | 20 security sources ([security-sources.json](../infra/security-sources.json)): 24 h of background and the XYZ001 trail |
| [03_triage_app_only.py](03_triage_app_only.py) | [01](../docs/experiments/01-app-only-lake-access.md) | Calls Triage MCP with an app-only token (the test app) and prints each answer |
| [02_load_scenario.py](02_load_scenario.py) | Step 3 (test data) | Loads incident XYZ001's process events (Analytics) and its script (lake only); the analytics rule raises the incident |
| [01_smoke_query_tools.py](01_smoke_query_tools.py) | 01 (preparation) | Runs one query through the Analytics tool and the Graph advanced hunting tool as the signed-in user |

## The hosted agent

[investigator.py](investigator.py) is the Foundry hosted agent (Agent Framework, Responses protocol): the thin adapter
of [ADR-0004](../docs/adr/ADR-0004-agent-framework.md) between the framework and `sentinel_agent`. `azd deploy
sentinel-investigator` uploads this folder (`requirements.txt`, remote build); the postdeploy hook
[grant-sentinel-investigator.sh](../infra/scripts/grant-sentinel-investigator.sh) gives the agent identity its roles.
Ask it: `azd ai agent invoke sentinel-investigator "<question>"`.

## The agent's tools (`sentinel_agent/`)

| Module | Role |
|---|---|
| [query.py](sentinel_agent/query.py) | The shared shapes: `QueryRequest`, `RouteDecision`, `QueryResult` ([ADR-0001](../docs/adr/ADR-0001-mcp-or-api.md)) |
| [tier_router.py](sentinel_agent/tier_router.py) | Plans each query: lake-only tables to the lake; otherwise Analytics for the part inside the retention, lake for the older part ([ADR-0003](../docs/adr/ADR-0003-tier-routing.md)) |
| [table_catalog.py](sentinel_agent/table_catalog.py) | Each table's plan and retentions from the workspace (`Auxiliary` = lake-only) |
| [query_tools.py](sentinel_agent/query_tools.py) | `AnalyticsTool` (Log Analytics query API) and `LakeHuntingTool` (Graph `runHuntingQuery`, always with a `Timespan`) |
| [datagen/network_sessions.py](datagen/network_sessions.py) | Synthetic network sessions (CommonSecurityLog column names), reproducible by seed |
| [datagen/security_sources.py](datagen/security_sources.py) | Background rows per column layout and the XYZ001 trail across sources |
| [datagen/scenario.py](datagen/scenario.py) | Finds the latest XYZ001 scenario and its start time |
| [datagen/logs_ingestion.py](datagen/logs_ingestion.py) | Sends rows through the Logs Ingestion API (used by `00_` and `02_`) |
| [triage_probe.py](sentinel_agent/triage_probe.py) | Calls Triage MCP `initialize` with a token and reports the claims and the answer (experiment 01) |
| [investigation.py](sentinel_agent/investigation.py) | The agent's tools, framework-free: `run_query` (route, run, trace), `expand_to_lake` and `list_tables` |
| [lake_expansion.py](sentinel_agent/lake_expansion.py) | Which lake-only tables can mention a host, IP, user or domain; the count and detail queries |
| [http_client.py](sentinel_agent/http_client.py) | JSON over HTTPS with the standard library; times each call and counts bytes |

Tests (no Azure call): `PYTHONPATH=src uv run python -m unittest discover -s tests`

