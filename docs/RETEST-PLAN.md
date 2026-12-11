# Retest plan

What to run again when a product, an SDK or a policy changes, so that the findings stay true.

| Experiment | Retest when | How | Last run |
|---|---|---|---|
| [00](experiments/00-environment.md) steps 12–15 | Microsoft answers the support request or the [Q&A question](https://learn.microsoft.com/answers/questions/6081868/microsoft-sentinel-data-exploration-mcp-returns-te); the Data exploration or lake KQL API docs change | Probe the lake KQL API and the Data exploration `initialize` call with a user token; expect 404 `TenantNotFound` today | 2026-12-10 |
| [00](experiments/00-environment.md) step 18 | The Triage collection page or its tools change | In VS Code: `FetchAdvancedHuntingTablesOverview`, then `SecurityIncident \| take 1` | 2026-12-10 |
| [00](experiments/00-environment.md) step 19 | The Triage collection page or its tools change | `src/00_send_lake_probe.py`, wait 2 hours, query `LakeProbe_CL` through Triage | pending |
| [00](experiments/00-environment.md) step 17 | The Sentinel Platform Services app gets app roles | `az ad sp show --id 4500ebfb-89b6-4b14-a480-7f749797bfcd --query appRoles` | 2026-12-10 |
| [04](experiments/04-benchmark.md) | The model, its price, the agent's tools or instructions change | `PYTHONPATH=src uv run python eval/run_benchmark.py`, wait 5 min, `eval/build_report.py <stamp>` | 2026-12-11 |
