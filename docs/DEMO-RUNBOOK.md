# Demo runbook

A step-by-step script to show the results, written so that someone else can run it.

## Before the demo

- [ ] Environment up: `az resource list -g rg-<env> -o table` lists the SIEM workspace (`log-siem-…`) with Sentinel.
- [ ] Defender portal: Settings → Microsoft Sentinel → SIEM workspaces shows the workspace **Connected** and **Primary**.
- [ ] VS Code: the Sentinel MCP server `https://sentinel.microsoft.com/mcp/triage` is added and signed in; `FetchAdvancedHuntingTablesOverview` answers.
- [ ] Test data loaded at least **2 hours** before the demo (new tables and lake data take 90 to 120 minutes, G5).
- [ ] MCP server warm: run `PYTHONPATH=services/mcp-server:scripts/checks uv run python scripts/checks/check_mcp_server.py` a few minutes before (a cold start adds 8 to 11 s).
- [ ] Test data loaded at least 2 hours before: `scripts/test-data/load_scenario.py`, `04_load_network_sessions.py`, `05_load_security_sources.py`.

## Steps

| # | Do | Show | Say |
|---|---|---|---|
| 1 | `azd ai agent invoke sentinel-investigator "Investigate the incident XYZ001 and show me the script which was used to trigger it"` | The answer: incident and command line (Analytics), script content (lake) | The agent uses only its own identity; each piece of evidence is labelled with its tier |
| 2 | Ask the cross-source question of [experiment 03](experiments/03-cross-source-investigation.md) | The timeline across email, process, DNS, firewall and network sessions | Most sources are lake only: `expand_to_lake` counts hits across 19 tables in one query, then reads only the tables with hits |
| 3 | Application Insights → the run's trace | Spans `sentinel.query` with `route.tier`, `route.reason`, rows, bytes, latency, under the `sentinel-mcp-server` role | Every query is measured; the cost report adds these up |
| 4 | Same trace: the agent's `POST /mcp` calls and the server's `tools/call` spans | One trace from the agent through our MCP server to the Log Analytics and Graph calls | The tools run in our own MCP server on Azure Functions; the agent sends its own tokens, so the server needs no Sentinel permission |

## If something fails

Recorded answers of experiments [02](experiments/02-reference-question.md) and [03](experiments/03-cross-source-investigation.md) can be shown if a live run fails or is slow (cross-source runs take 2 to 4 minutes).
