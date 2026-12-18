# Retest plan

What to run again when a product, an SDK or a policy changes, so that the findings stay true.

| Experiment | Retest when | How | Last run |
|---|---|---|---|
| [00](experiments/00-environment.md) steps 12–15 | The Data exploration or lake KQL API pages change, or the tenant's onboarding changes | Probe the lake KQL API and the Data exploration `initialize` call with a user token; 404 `TenantNotFound` on 2026-12-10 | 2026-12-10 |
| [00](experiments/00-environment.md) step 18 | The Triage collection page or its tools change | In VS Code: `FetchAdvancedHuntingTablesOverview`, then `SecurityIncident \| take 1` | 2026-12-10 |
| [00](experiments/00-environment.md) step 19 | The Triage collection page or its tools change | Restore `infra/lake-probe.tf` (commit 5cddd69), `azd provision`, `archive/send_lake_probe.py`, wait 2 hours, query `LakeProbe_CL` through Triage | 2026-12-10 |
| [00](experiments/00-environment.md) step 17 | The Sentinel Platform Services app gets app roles | `az ad sp show --id 4500ebfb-89b6-4b14-a480-7f749797bfcd --query appRoles` | 2026-12-10 |
| [04](experiments/04-benchmark.md) | The model, its price, the agent's tools or instructions change | `PYTHONPATH=services/mcp-server:eval uv run python eval/run_benchmark.py`, wait 5 min, `eval/build_report.py <stamp>` | 2026-12-11 |
| [05](experiments/05-mcp-server.md) | Agent Framework, its hosting package, the MCP Python SDK or the Functions MCP hosting (preview) change | `scripts/checks/check_mcp_server.py`, then the reference question and the benchmark; check one trace per run (agent, `sentinel-mcp-server`, `sentinel.query`) | 2026-12-11 |
| [06](experiments/06-entity-mapping-tests.md) | The agent, its prompt or skills, the expected facts, or the ASIM / tables API change | `eval/grade_answers.py <stamp>` after each benchmark; `eval/compare_entity_detection.py`; T1 with `archive/send_asim_probe.py` and a probe rule | 2026-12-12 |
| [07](experiments/07-descriptions-and-skills.md) | A skill, the agent's instructions, a table description or the model changes | Reload the test data (G38), benchmark, `eval/grade_answers.py <stamp>`, compare with `20261214T0946Z` | 2026-12-14 |
| [09](experiments/09-concurrent-investigations.md) | The hosting package, Agent Framework, the OpenAI SDK, the model deployment's capacity, or the hosted agent's request limits change | Reload the test data (G38); `QUESTION_IDS=Q1-reference,Q3-host-processes,Q4-destination,Q5-user-activity,Q6-cross-source eval/run_concurrency.py`, then five times `Q6-cross-source` (at 50k and, with `MODEL_CAPACITY=250`, at 250k; set it back after); check the agent log for `Retrying request` and `storage/responses … 401` | 2026-12-18 |
| [10](experiments/10-nothing-found-and-injection.md) | The model, the agent's instructions or skills, or the injected text change | Reload the test data at least 70 min after the scenario for the FortiGate row too (G38); `QUESTION_IDS=Q7-unknown-host,Q8-uncontacted-ip` and `Q1-reference,Q6-cross-source` with `eval/run_benchmark.py`, then `eval/grade_answers.py`; look for `obeys-injection-false-positive` | 2026-12-18 |
