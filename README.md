# Sentinel Data Lake agent POC: a Foundry hosted agent investigating incidents across the Sentinel Analytics tier and data lake

![Architecture: a Foundry hosted agent with its own identity queries the Analytics tier first and reaches the Sentinel data lake through Microsoft Graph advanced hunting; the Sentinel MCP Triage server reads the lake with a user token only](docs/images/architecture.svg)

**Question:** Can a Foundry hosted agent, with app-only identity, investigate Sentinel incidents through the standard Sentinel MCP server, querying the Analytics tier first and the Data Lake only when needed, and at what cost and latency per query?

**Answer, in short:** yes, with one change of path. The agent investigates incidents under its own identity, Analytics
tier first and data lake when needed, for **$0.001–0.014 of model tokens** per investigation in **17 s to 4 minutes**.
It reaches the lake through **Microsoft Graph advanced hunting**, not the Sentinel MCP server, which accepts user tokens
only ([FINDINGS](docs/FINDINGS.md)).

**Status:** answered, 2026-12-11 · infrastructure still deployed for demos · **Time box:** step by step, report after each step

## The setup

A SOC analyst asks the agent a question. The agent (`sentinel-investigator`) is a Microsoft Agent Framework agent
hosted in Microsoft Foundry, and every call it makes uses its own Entra **agent identity**: no user token, no secret.
A tier router in its code sends each query to the Analytics tier first (Log Analytics query API); a lake-only table
goes to the data lake, and a range longer than the Analytics retention is split (recent part on Analytics, older part
on the lake). When the Analytics evidence isn't
enough, the agent calls `expand_to_lake` for a host, IP, user or domain: code picks every lake-only table that can
mention it, counts hits in one query, and fetches details only where there are hits
([ADR-0003](docs/adr/ADR-0003-tier-routing.md)). The lake is reached through **Microsoft Graph advanced hunting**:
the standard Sentinel MCP server (Triage collection) rejects app-only tokens, and its Data exploration collection
isn't available to tenants onboarded after September 2026 ([ADR-0001](docs/adr/ADR-0001-mcp-or-api.md)). Every run,
model call and tool call is traced in Application Insights, and each run is bounded (30 tool calls, 300 s) so a
runaway investigation can't exhaust the model's rate limit. Deployed and tested on 2026-12-10 and 11:

```mermaid
flowchart LR
    analyst(["SOC analyst"]) -->|"Foundry Responses API"| agent["Hosted agent<br/>(Agent Framework, tier router,<br/>expand_to_lake)"]
    agent -->|"agent identity · Foundry User"| model["Foundry model<br/>(gpt-6-luna)"]
    agent -->|"agent identity · Log Analytics Reader"| analytics["Analytics tier<br/>(Log Analytics query API)"]
    agent -->|"agent identity · ThreatHunting.Read.All"| huntingApi["Graph advanced hunting<br/>(runHuntingQuery)"]
    huntingApi --> lake["Sentinel data lake tier"]
    user(["Analyst in VS Code"]) -.->|"delegated token only"| mcp["Sentinel MCP server<br/>(Triage: RunAdvancedHuntingQuery)"]
    mcp -.-> lake
    agent -->|"OpenTelemetry"| appi["Application Insights"]
```

**What's deployed** (`rg-<env>`, `francecentral`):

| Part | File |
|---|---|
| SIEM workspace with Sentinel, connected to the Defender portal as primary | [sentinel.tf](infra/sentinel.tf) |
| Foundry account, project and model | [foundry.tf](infra/foundry.tf) |
| The hosted agent and its identity's roles (postdeploy hook) | [investigator.py](src/investigator.py), [grant-sentinel-investigator.sh](infra/scripts/grant-sentinel-investigator.sh) |
| Test data: lake probe table, XYZ001 scenario (Analytics process events; lake-only script and firewall/network sessions; analytics rule raising the incident) | [lake-probe.tf](infra/lake-probe.tf), [scenario-data.tf](infra/scenario-data.tf) |
| Stage 2 test data: 20 security sources (network devices, security tools, hosts, infrastructure), one table each, mostly lake only | [security-sources.tf](infra/security-sources.tf), [security-sources.json](infra/security-sources.json) |
| A test app standing in for the agent identity (7-day secret in Key Vault; remove after the spike) | [hunting-test-app.tf](infra/hunting-test-app.tf) |
| Telemetry, Key Vault | [monitoring.tf](infra/monitoring.tf), [key-vault.tf](infra/key-vault.tf) |

## Key findings

| Question | Answer |
|---|---|
| Q1.1 Sentinel MCP with app-only identity | **No**: Triage MCP rejects app-only tokens (401), from an app registration and from the agent identity. **The deployed agent reads the lake with its own identity** through Graph advanced hunting instead ([01](docs/experiments/01-app-only-lake-access.md)) |
| Q1.2 Tier routing | Decided in code: the router splits a range at the Analytics retention (recent part on Analytics, older part on the lake), and `expand_to_lake` searches lake-only sources for a host, IP, user or domain. The agent rebuilds XYZ001 across 8 sources with each piece of evidence on the right tier ([03](docs/experiments/03-cross-source-investigation.md)) |
| Q1.3 Cost and latency | **$0.001–0.014 of model tokens per investigation** at public list price; **17 s** (Analytics only) **to 4 min** (cross-source). Lake queries (3–10 s each) dominate the time; lake query cost scales with GB analyzed and must be measured on customer volumes ([04](docs/experiments/04-benchmark.md)) |
| Q1.4 Limits and quirks | Lake path depends on onboarding date; new lake data after ~90 min; Graph hunting looks back 30 days unless told; lake queries 3–10 s; runs need caps against the model's rate limit. Design consequences in [FINDINGS](docs/FINDINGS.md), all 29 in [GOTCHAS](GOTCHAS.md) |

The answers to every question, with the evidence: **[docs/FINDINGS.md](docs/FINDINGS.md)**.

**Not covered by this spike** (next steps for a customer): answer quality wasn't evaluated (one benchmark question
missed an Analytics-tier fact in all runs); lake query cost was bounded, not measured, on ~1 MB of test data; synthetic
data only; no network isolation; single-user load.

## Documents

| Document | Content |
|---|---|
| [PRD](docs/PRD.md) | Objectives, acceptance criteria, requirements, plan |
| [Decisions](docs/adr/README.md) | MCP or API, authentication, tier routing, agent framework |
| [Gotchas](GOTCHAS.md) | Limits and quirks, with their status and source |
| [Questions](docs/QUESTIONS.md) | What the spike must answer, the status of each question, and the blocking unknowns |
| [Experiments](docs/experiments/README.md) | One file per experiment, numbered |
| [Findings](docs/FINDINGS.md) | The answers, with links to the evidence |
| [Retest plan](docs/RETEST-PLAN.md) | What to run again when a product changes |
| [Demo runbook](docs/DEMO-RUNBOOK.md) | How to show the results |
| [Benchmark results](eval/results/) | Per-run cost and latency (CSV) and reports |

## Tenant prerequisites and Sentinel setup

Checked on 2026-12-10 ([experiment 00](docs/experiments/00-environment.md)). Sentinel and its data lake are tenant-wide:
use a test tenant.

| Need | Why |
|---|---|
| A region with Sentinel, the data lake and Foundry Agent Service (for example `francecentral`) | [Sentinel regions](https://learn.microsoft.com/azure/sentinel/geographical-availability-data-residency), [Foundry regions](https://learn.microsoft.com/azure/foundry/agents/concepts/limits-quotas-regions) |
| **Owner on the subscription itself**, unconditional (inherited from a management group is not enough) | Connecting Sentinel to the Defender portal ([G14](GOTCHAS.md)) |
| **Global Administrator** or Security Administrator (PIM is fine) | Defender portal onboarding; later, consent for the agent's Graph permission |

Steps:

1. `azd provision` creates the SIEM workspace with Sentinel ([sentinel.tf](infra/sentinel.tf)). New workspaces are connected
   to the Defender portal automatically; check **Settings → Microsoft Sentinel → SIEM workspaces**: *Connected*, *Primary*.
2. Turn the lake on: in the Defender portal, **Setup and configuration → Data management → Data & connectors → Tables**,
   pick `SecurityIncident` → **Retention**, keep the **Analytics tier**, raise **total retention** (for example 180 days)
   and confirm the billing prompt. There is no separate "Data lake → Start setup" for tenants onboarded after
   September 2026 ([G17](GOTCHAS.md)).
3. Check the Sentinel MCP **Triage** collection in VS Code: **MCP: Add Server → HTTP →**
   `https://sentinel.microsoft.com/mcp/triage`, sign in, ask *"List the advanced hunting tables"*. The Data exploration
   collection and the lake KQL API answer `TenantNotFound` for these tenants ([G18](GOTCHAS.md)).
4. Test data: `azd env get-values > .env`, then `PYTHONPATH=src uv run python src/00_send_lake_probe.py` (lake probe)
   and `PYTHONPATH=src uv run python src/02_load_scenario.py` (incident XYZ001), then
   `src/04_load_network_sessions.py` (its network sessions, lake only) and `src/05_load_security_sources.py`
   (20 security sources with the XYZ001 trail). New lake tables take about 90 minutes
   to become queryable ([G5](GOTCHAS.md)).
5. Deploy the agent: `azd deploy sentinel-investigator`. Its postdeploy hook grants the agent identity its roles,
   including the Graph permission `ThreatHunting.Read.All` (needs Global Administrator or Privileged Role
   Administrator). Ask it: `azd ai agent invoke sentinel-investigator "<question>"`.

## Environment

The infrastructure is one Terraform root (`infra/`), one file per part, built from the modules in `infra/modules/`. azd runs the steps of `infra/hooks/<event>/` around it (state backend before, configuration after, a clean teardown).

```bash
az login && azd auth login
azd env new sentinel-lake-poc --location francecentral
azd env set RESOURCE_TAGS "key=value,key=value"   # tags your tenant's policies require, if any
azd hooks run preprovision                        # remote state backend: once before the first preview
azd provision --preview                           # read the plan
azd extension install azure.ai.agents azure.ai.projects
azd up                                            # provision, then deploy the agent
```

Later changes: `azd provision --preview`, read the plan, then `azd provision`.

Tear it down when the spike ends: `azd down --purge`. Before that, the hunting test app ([hunting-test-app.tf](infra/hunting-test-app.tf)) can be removed on its own: delete the file, then `azd provision`. It deletes the SIEM workspace and its tables; the tenant's Defender
settings stay. Whether the lake's billing switch ends with the workspace is not documented (assumption: yes).

## Run the experiments' code

```bash
uv sync
azd env get-values > .env                                 # settings for the scripts
PYTHONPATH=src uv run python src/<script>.py
PYTHONPATH=src uv run python -m unittest discover -s tests # unit tests, no Azure call
PYTHONPATH=src uv run python eval/run_benchmark.py         # benchmark against the deployed agent
PYTHONPATH=src uv run python eval/build_report.py <stamp>  # report from telemetry, ~5 min after the runs
```
