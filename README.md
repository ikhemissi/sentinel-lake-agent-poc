<div align="center">

# Sentinel investigation agent

**An AI agent that investigates Microsoft Sentinel incidents with its own identity: fast Analytics data first, the
cheaper data lake only when it needs it.** A spike on Microsoft Foundry hosted agents, an MCP server on Azure Functions
and Microsoft Graph advanced hunting, with every result measured and every claim linked to its evidence.

[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg?style=flat-square)](LICENSE)
[![IaC: Terraform](https://img.shields.io/badge/IaC-Terraform-623CE4?style=flat-square&logo=terraform)](infra)
[![Deploy: azd](https://img.shields.io/badge/deploy-azd-0078D4?style=flat-square)](azure.yaml)
[![Protocol: MCP](https://img.shields.io/badge/protocol-MCP-555555?style=flat-square)](https://modelcontextprotocol.io)
[![Validated: December 2026](https://img.shields.io/badge/validated-December%202026-2EA44F?style=flat-square)](#results)
[![CI](https://img.shields.io/github/actions/workflow/status/ikhemissi/sentinel-lake-agent-poc/ci.yml?branch=main&style=flat-square&label=CI)](https://github.com/ikhemissi/sentinel-lake-agent-poc/actions/workflows/ci.yml)

[**In 30 seconds**](#in-30-seconds) · [**How it works**](#how-it-works) · [**Results**](#results) · [**Try it**](#try-it) · [**Learn more**](#learn-more)

</div>

![How it works: the analyst asks the hosted agent, which has its own Entra identity and playbooks; the agent calls our MCP server on Azure Functions with its own tokens; the server queries the Analytics tier first and the data lake when needed; every query is traced with its tier and reason](docs/images/how-it-works.svg)

## In 30 seconds

- **It works, on its own identity.** A Foundry hosted agent investigates incidents with its Microsoft Entra agent
  identity: no user sign-in, no secret. It rebuilt a multi-step attack from 8 log sources, each fact labelled with the
  tier it came from ([03](docs/experiments/03-cross-source-investigation.md)).
- **Cheap and fast enough.** $0.001 to $0.014 of model tokens per investigation at public list price; 17 seconds to 4
  minutes. A full scan of a 10 GB lake table was billed $0.026 ([04](docs/experiments/04-benchmark.md),
  [08](docs/experiments/08-lake-query-cost.md)).
- **"Analytics first, lake when needed" is decided in code**, not by the model: a router and a lake expansion in our
  MCP server, unit-tested and traced per query ([ADR-0003](docs/adr/ADR-0003-tier-routing.md)).
- **Answers are graded by code against known facts.** 1.00 recall on the scenario the playbooks were written for;
  "nothing found" when there is nothing; an instruction hidden in a log line reported, never obeyed. On incident types
  it had no playbook for: **0.69 and 0.00 at first, 0.75 to 0.88** after two fixes, with wide spread between runs
  ([07](docs/experiments/07-descriptions-and-skills.md), [10](docs/experiments/10-nothing-found-and-injection.md),
  [11](docs/experiments/11-unseen-incident-types.md)).
- **Five investigations at once** complete on a model deployment sized for them (250k tokens per minute); at 50k, the
  heavy ones complete too when sent as background responses (5/5, up to 496 s); a foreground request ends at about
  300 s ([09](docs/experiments/09-concurrent-investigations.md), [12](docs/experiments/12-long-responses-and-upgrade.md)).
- **Unattended callers** (a Sentinel playbook, a scheduler) should send background responses, poll, and resubmit after
  a deadline: a run interrupted by a restart is lost unless the host's recovery is on, and with recovery on, 2 of 12
  runs still ended without an answer at 50k tokens per minute, so it stays off
  ([13](docs/experiments/13-background-recovery.md)).

Everything is synthetic test data in a test tenant. Full answers: [FINDINGS](docs/FINDINGS.md) · limits and quirks
met on the way: [GOTCHAS](GOTCHAS.md) (49).

## How it works


- **Where a query runs.** The model picks the table and writes the KQL; the server decides the tier. A lake-only table
  goes to the lake; otherwise the part of the time range inside the table's Analytics retention runs on Analytics and
  only the older part on the lake. Each row comes back tagged with its tier and the reason.
- **How the lake is searched.** When Analytics doesn't explain what happened, `expand_to_lake` takes one host, IP, user
  or domain, finds every lake-only table with a column for it (read from the tables' own schemas), counts hits in all of
  them with one query, then returns rows from the tables with the fewest hits: rare sources are the unusual ones.
- **What to look for.** Short playbooks (agent skills) per kind of incident, plus a general one for the rest, and the
  table and column descriptions the tools return with the rows ([ADR-0006](docs/adr/ADR-0006-entity-mapping-and-guidance.md)).
- **Who can do what.** The agent sends its own tokens with each tool call, so queries run with its roles (Log Analytics
  Reader, Graph `ThreatHunting.Read.All`); the MCP server itself holds no Sentinel permission
  ([ADR-0005](docs/adr/ADR-0005-mcp-server.md)).

Why not the Sentinel MCP server: its tools are built for assistants acting for a signed-in analyst; with the agent's
own identity they answered 401 in this tenant (retested on 2026-12-29), so the agent reads the lake through Graph
advanced hunting, which returned lake-only tables in our tests ([01](docs/experiments/01-app-only-lake-access.md)).

<details><summary>Full architecture</summary>

![Architecture: a Foundry hosted agent with its own identity loads an investigation playbook (skill) for the kind of incident and calls our MCP server on Azure Functions with its own tokens; the server reads the table metadata, queries the Analytics tier first and reaches the Sentinel data lake through Microsoft Graph advanced hunting, finding entity columns from each table's schema; the Sentinel MCP Triage server reads the lake with a user token only](docs/images/architecture.svg)

</details>

<details><summary>One investigation, step by step</summary>

*"Investigate the incident XYZ001 and show me the script which was used to trigger it"*, on synthetic test data
([experiment 02](docs/experiments/02-reference-question.md), [03](docs/experiments/03-cross-source-investigation.md)):

```mermaid
sequenceDiagram
    participant A as Analyst
    participant G as Agent (model)
    participant S as Our MCP server<br/>(router, expand_to_lake)
    participant LA as Analytics tier<br/>(Log Analytics API)
    participant L as Data lake<br/>(Graph advanced hunting)
    A->>G: Investigate XYZ001, show the script
    G->>S: run_query (+ the agent's tokens)
    S->>LA: SecurityIncident, SecurityAlert
    LA-->>S: incident, host fin-ws-042, user j.doe
    S-->>G: rows, tier: analytics
    G->>S: run_query: process events on the host
    S->>LA: process events
    LA-->>S: Word → cmd → hidden encoded PowerShell → scheduled task
    S-->>G: rows, tier: analytics
    G->>S: run_query: script archive
    S->>L: lake-only table
    L-->>S: the script's content
    S-->>G: rows, tier: lake
    G->>S: expand_to_lake(host fin-ws-042)
    S->>L: count in 19 tables, then details of the 4–5 with hits
    L-->>S: DNS lookup, 1.8 MB download, last contact
    S-->>G: hits and rows, tier: lake
    G-->>A: timeline, script, each fact labelled with its tier
```

| Step | Table | Tier | Why there |
|---|---|---|---|
| Find the incident and its alerts | `SecurityIncident`, `SecurityAlert` | Analytics | Recent, inside the retention |
| What ran on the host | process events | Analytics | Recent endpoint data |
| The script's content | script archive | Lake | Lake-only table (archives are kept cheaply) |
| What else the host did | 19 lake-only sources, counted at once | Lake | `expand_to_lake`, because Analytics didn't show the network side |
| DNS, firewall, network detail | the 4–5 tables with hits | Lake | Read only where the count found something |

</details>

<details><summary>Sentinel in two minutes (glossary)</summary>

| Term | In plain words |
|---|---|
| **Microsoft Sentinel** | Microsoft's cloud SIEM: it collects security logs from many sources, raises alerts and groups them into incidents |
| **Workspace, table** | Sentinel stores logs in a Log Analytics *workspace*, one *table* per kind of log (`SecurityIncident`, firewall logs, …) |
| **KQL** | Kusto Query Language, the query language for these tables (`SecurityIncident \| where Severity == "High"`) |
| **Analytics tier** | Where recent data lives (here 90 days): indexed, fast to query, used by detection rules; you pay mostly at ingestion |
| **Data lake tier** | Where long-term data lives (up to 12 years): cheap to store, slower to query, billed per GB a query reads. By default it also holds a copy of the Analytics data |
| **Lake-only table** | A table sent only to the lake, for high-volume logs (firewalls, DNS, network devices) that would be too costly in Analytics |
| **Advanced hunting** | Running KQL over Sentinel and Defender data; available in the Defender portal and through the **Microsoft Graph API** (`runHuntingQuery`), which can read lake tables too |
| **Sentinel MCP server** | Microsoft's [Model Context Protocol](https://modelcontextprotocol.io) server that gives AI tools ready-made Sentinel tools (list incidents, run a hunting query, …) |
| **Foundry hosted agent** | An agent whose code runs inside Microsoft Foundry; here a Python [Agent Framework](https://learn.microsoft.com/agent-framework/) agent |
| **Agent identity** | The Microsoft Entra identity Foundry gives each hosted agent; roles and permissions are granted to it, like to an app |

</details>

<details><summary>Where the data is, and the API and permission for each tier</summary>

| Tier | What's there (in this POC) | Speed and cost | API the agent calls | Permission of the agent identity |
|---|---|---|---|---|
| Analytics | Incidents, alerts, process events, email, Windows events | ~0.5 s per query; no per-query charge | [Log Analytics query API](https://learn.microsoft.com/azure/azure-monitor/logs/api/overview) | *Log Analytics Reader* on the workspace |
| Data lake | Firewall, DNS, network access, syslog sources, script archive (20 lake-only tables) and the copy of Analytics data | 3 to 10 s per query; billed per GB read | [Graph `runHuntingQuery`](https://learn.microsoft.com/graph/api/security-security-runhuntingquery) | Graph application permission `ThreatHunting.Read.All` |

The agent doesn't call these APIs itself: it calls **our MCP server** (Azure Functions) and sends its own tokens with
each call, so the queries above still run as the agent identity, with its roles; the server holds no Sentinel
permission ([experiment 05](docs/experiments/05-mcp-server.md), [ADR-0005](docs/adr/ADR-0005-mcp-server.md)).

Why not the Sentinel MCP server: in this tenant its *Triage* tools read both tiers on 2026-12-10 for a signed-in analyst (for
example from VS Code). The agent's own identity got 401, with a token for another audience than the one Triage takes
([correction](docs/experiments/01-app-only-lake-access.md#correction-2026-12-31)), so app-only access is still open. Its *Data
exploration* tools serve tenants onboarded to the data lake before September 2026. The Sentinel MCP connector for Logic
Apps accepts a service principal, but on 2026-12-29 it offered only its Entity Analyzer action, which answered
`TenantNotFound` in this tenant ([experiment 01](docs/experiments/01-app-only-lake-access.md)).

</details>

## Results

| Question | Answer | Evidence |
|---|---|---|
| Can the agent use the Sentinel MCP server with its own identity? | Not shown: the tests of 2026-12-10 and 2026-12-29 used another token audience than the one Triage takes ([correction](docs/experiments/01-app-only-lake-access.md#correction-2026-12-31)). Graph advanced hunting works with the agent's identity | [01](docs/experiments/01-app-only-lake-access.md) |
| Can "Analytics first, lake when needed" be decided in code? | Yes: router and lake expansion, unit-tested, every query traced with tier and reason | [03](docs/experiments/03-cross-source-investigation.md) |
| What does an investigation cost and take? | $0.001–0.014 of model tokens, 17 s–4 min; lake queries are the slow part (3–10 s each) | [04](docs/experiments/04-benchmark.md) |
| Can the tools live in our own MCP server without its own permissions? | Yes: the agent passes its own tokens; ~60 ms per call warm, 8–11 s on a cold start | [05](docs/experiments/05-mcp-server.md) |
| How good are the answers? | 1.00 recall on the playbooks' scenario; 0.75–0.88 on incident types without a playbook (from 0.69 and 0.00), with wide spread between runs; no invented evidence; hidden instructions not obeyed | [07](docs/experiments/07-descriptions-and-skills.md), [10](docs/experiments/10-nothing-found-and-injection.md), [11](docs/experiments/11-unseen-incident-types.md) |
| What does a lake query cost? | $0.00625 per GB of data in its time range, whatever the columns; an empty range costs nothing; a lake expansion pays for every table it counts | [08](docs/experiments/08-lake-query-cost.md) |
| Five investigations at once? | Yes once the model is called without streaming (rate limits are then retried) and sized for it: 5/5 at 250k tokens per minute, and 5/5 at 50k as background responses (a foreground request ends at about 300 s) | [09](docs/experiments/09-concurrent-investigations.md), [12](docs/experiments/12-long-responses-and-upgrade.md) |
| Can it run unattended, past 5 minutes? | Yes as background responses (912 s completed); the caller polls and resubmits after a deadline. Crash recovery works but stays off: in its required mode 2 of 12 runs ended without an answer at 50k tokens per minute | [12](docs/experiments/12-long-responses-and-upgrade.md), [13](docs/experiments/13-background-recovery.md) |
| What can be private? | Key Vault and storage behind a network security perimeter; Foundry, the workspaces and the agent's calls stay public with Entra authentication | [ADR-0007](docs/adr/ADR-0007-network-isolation.md) |

## Try it

You need a **test tenant**: Sentinel and its data lake are tenant-wide.

| Need | Why |
|---|---|
| A region with Sentinel, the data lake and Foundry Agent Service (for example `francecentral`) | [Sentinel regions](https://learn.microsoft.com/azure/sentinel/geographical-availability-data-residency), [Foundry regions](https://learn.microsoft.com/azure/foundry/agents/concepts/limits-quotas-regions) |
| Owner on the subscription itself (not inherited) | Connecting Sentinel to the Defender portal ([G14](GOTCHAS.md)) |
| Global Administrator or Security Administrator (PIM is fine) | Defender onboarding, and consent for the agent's Graph permission |

```bash
git clone https://github.com/ikhemissi/sentinel-lake-agent-poc && cd sentinel-lake-agent-poc && uv sync
azd extension install azure.ai.agents azure.ai.projects
azd env new sentinel-lake-poc --location francecentral
azd provision --preview                  # read the plan
azd up                                   # infrastructure, MCP server and agent
azd env get-values > .env
PYTHONPATH=services/mcp-server:scripts/test-data uv run python scripts/test-data/load_scenario.py   # incident XYZ001
azd ai agent invoke sentinel-investigator "Investigate the incident XYZ001 and show me the script which was used to trigger it"
```

`azd ai agent invoke` waits for the answer, which suits questions under about 5 minutes; for longer ones send a
background response and poll it, as [eval/run_benchmark.py](eval/run_benchmark.py) does ([G43](GOTCHAS.md)).

Before the first incident, save the analytics rule *XYZ001* once in the Defender portal (**Investigation & response →
Detection → Analytics**, [G41](GOTCHAS.md)); new lake rows become readable after 20 to 90 minutes ([G5](GOTCHAS.md)).

<details><summary>Full setup: Sentinel, the lake, test data, environment</summary>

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
4. Test data: `azd env get-values > .env`, then `PYTHONPATH=services/mcp-server:scripts/test-data uv run python scripts/test-data/load_scenario.py` (incident XYZ001), then
   `scripts/test-data/load_network_sessions.py` (its network sessions, lake only) and `scripts/test-data/load_security_sources.py`
   (20 security sources with the XYZ001 trail). New lake tables take about 90 minutes
   to become queryable ([G5](GOTCHAS.md)).
5. Deploy the MCP server, then the agent: `azd deploy sentinel-mcp-server`, then `azd deploy sentinel-investigator`.
   The agent's postdeploy hook grants the agent identity its roles, including the Graph permission
   `ThreatHunting.Read.All` (needs Global Administrator or Privileged Role Administrator), and lets it call the MCP
   server (its app role and allowed client id). Ask it: `azd ai agent invoke sentinel-investigator "<question>"`.
   Check the MCP server alone as the deployer: `PYTHONPATH=services/mcp-server:scripts/checks uv run python scripts/checks/check_mcp_server.py` (lake calls
   answer 403 for a user token, [G23](GOTCHAS.md)).

### Environment

The infrastructure is one Terraform root (`infra/`), one file per part, built from the modules in `infra/modules/`. azd runs the steps of `infra/hooks/<event>/` around it (state backend before, configuration after, a clean teardown).

```bash
az login && azd auth login
azd env new sentinel-lake-poc --location francecentral
azd env set RESOURCE_TAGS "key=value,key=value"   # tags your tenant's policies require, if any
azd hooks run preprovision                        # remote state backend: once before the first preview
azd provision --preview                           # read the plan
azd extension install azure.ai.agents azure.ai.projects
azd up                                            # provision, then deploy the MCP server and the agent
```

Later changes: `azd provision --preview`, read the plan, then `azd provision`. If the preview fails with 403
`AuthorizationFailure`, a tenant policy closed the state account: run `infra/scripts/bootstrap-tfstate.sh` first ([G35](GOTCHAS.md)).

Tear it down when the spike ends: `azd down --purge`. The early test resources (the lake probe table and the hunting test app of experiments 00, 01 and 08) were removed on
2026-12-18; `infra/lake-probe.tf` and `infra/hunting-test-app.tf` are in git history (commit 5cddd69). `azd down` deletes the SIEM workspace and its tables; the tenant's Defender
settings stay. Whether the lake's billing switch ends with the workspace is not documented (assumption: yes).

</details>

## What's inside

| Folder | What it is | Read |
|---|---|---|
| [services/agent](services/agent) | The hosted agent: instructions, skills, MCP client with its own tokens | [README](services/agent/README.md) |
| [services/mcp-server](services/mcp-server) | The MCP server: tier router, lake expansion, table catalogue, query clients | [README](services/mcp-server/README.md) |
| [scripts/test-data](scripts/test-data) | Loads the synthetic test data (scenario XYZ001, 20 sources, 10 GB lake volume) | [README](scripts/test-data/README.md) |
| [scripts/checks](scripts/checks) | Checks of the query clients and the MCP server; the lake-cost query sets | [README](scripts/checks/README.md) |
| [eval](eval) | Benchmark, cost report, answer grading, entity-detection comparison | [README](eval/README.md) |
| [infra](infra) | One Terraform root, deployed with azd | [README](infra/README.md) |
| [tests/contracts](tests/contracts) | What the two services must agree on (token header names) | — |
| [archive](archive) | One-off probes from the first experiments, kept for the record | [README](archive/README.md) |

Lint and every folder's tests, no Azure needed: `bash scripts/check.sh`. Benchmark and grading: [eval](eval/README.md).

## Learn more

| Document | What you'll find |
|---|---|
| [Findings](docs/FINDINGS.md) | The answer to each question, with links to the evidence |
| [Experiments](docs/experiments/README.md) | One file per experiment: goal, steps, results, evidence |
| [Gotchas](GOTCHAS.md) | 49 limits and quirks, each with its status and source |
| [Decisions](docs/adr/README.md) | Why each design choice was made (ADRs) |
| [Questions](docs/QUESTIONS.md) | What the spike set out to answer, and the status of each |
| [Demo runbook](docs/DEMO-RUNBOOK.md) | How to show it, step by step |
| [Retest plan](docs/RETEST-PLAN.md) | What to run again when a product or version changes |
