# Sentinel Data Lake agent POC: a Foundry hosted agent investigating incidents across the Sentinel Analytics tier and data lake

![Architecture: a Foundry hosted agent with its own identity loads an investigation playbook (skill) for the kind of incident and calls our MCP server on Azure Functions with its own tokens; the server reads the table metadata, queries the Analytics tier first and reaches the Sentinel data lake through Microsoft Graph advanced hunting, finding entity columns from each table's schema; the Sentinel MCP Triage server reads the lake with a user token only](docs/images/architecture.svg)

**The question.** Can an AI agent hosted in Microsoft Foundry investigate Microsoft Sentinel incidents on its own
identity, looking at recent, fast data first and at cheaper long-term data only when it needs to, and what does each
investigation cost and take?

**The answer.** Yes. The agent investigates with its own identity (no user sign-in, no secret), for **$0.001 to $0.014
of model tokens** per investigation, in **17 seconds to 4 minutes**. For the long-term data it uses the **Microsoft
Graph advanced hunting API**: the Sentinel MCP server, the standard way to connect AI tools to Sentinel, accepts only
tools acting for a signed-in user. The agent's tools now run in **our own MCP server** on Azure Functions, which the
agent calls with its own tokens. Details and evidence: [FINDINGS](docs/FINDINGS.md).

**Status:** phase 1 answered (2026-12-11). Phase 2 in progress: our own MCP server, answer quality, lake
query cost, concurrency and network isolation answered. The environment is still deployed for demos. Original question, word for word, in
[QUESTIONS](docs/QUESTIONS.md).

## Sentinel in two minutes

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

## Where the data is and how the agent reaches it

| Tier | What's there (in this POC) | Speed and cost | API the agent calls | Permission of the agent identity |
|---|---|---|---|---|
| Analytics | Incidents, alerts, process events, email, Windows events | ~0.5 s per query; no per-query charge | [Log Analytics query API](https://learn.microsoft.com/azure/azure-monitor/logs/api/overview) | *Log Analytics Reader* on the workspace |
| Data lake | Firewall, DNS, network access, syslog sources, script archive (20 lake-only tables) and the copy of Analytics data | 3 to 10 s per query; billed per GB read | [Graph `runHuntingQuery`](https://learn.microsoft.com/graph/api/security-security-runhuntingquery) | Graph application permission `ThreatHunting.Read.All` |

The agent doesn't call these APIs itself: it calls **our MCP server** (Azure Functions) and sends its own tokens with
each call, so the queries above still run as the agent identity, with its roles; the server holds no Sentinel
permission ([experiment 05](docs/experiments/05-mcp-server.md), [ADR-0005](docs/adr/ADR-0005-mcp-server.md)).

Why not the Sentinel MCP server: in this tenant its *Triage* tools read both tiers but answered 401 to the agent's own
identity, so they suit assistants acting for a signed-in analyst (they work, for example, from VS Code). Its *Data
exploration* tools serve tenants onboarded to the data lake before September 2026 ([experiment 01](docs/experiments/01-app-only-lake-access.md)).

## How the agent decides where to look

The model decides **what** to look for; code in the MCP server decides **where**, and logs why. Two mechanisms
([ADR-0003](docs/adr/ADR-0003-tier-routing.md)):

1. **Same table, older data: the router.** Each query names a table and a time range. A lake-only table goes to the
   lake. Otherwise the part of the range inside the table's Analytics retention runs on Analytics, and only the older
   part on the lake. *Example:* "incidents of the last 120 days" with 90 days of Analytics retention runs days 0–90 on
   Analytics and days 90–120 on the lake; each row comes back tagged with its tier.
2. **Other sources: `expand_to_lake`.** When the Analytics evidence doesn't explain what happened, the model asks to
   search the lake for one **host, IP address, user or domain**. Code finds every lake-only table with a column for it,
   read from the table's own schema (ASIM field names, then name patterns), **counts** hits in all of them with one query, then reads rows only from the tables with hits (at most 5
   tables, 20 rows each). *Example:* host `fin-ws-042` → 19 tables checked in one query, hits in DNS, firewall, network
   access and network sessions → 5 detail queries.

What to look for, per kind of incident, comes from **skills**: short playbooks the agent loads when the incident
matches (suspicious code on a host, account activity), and from the table and column descriptions the tools return
with the rows ([ADR-0006](docs/adr/ADR-0006-entity-mapping-and-guidance.md)).

Every query is traced in Application Insights with its tier, reason, rows, bytes and duration; each run stops after
30 tool calls or 300 seconds.

## One investigation, step by step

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

## What we learned

| Question | Answer |
|---|---|
| Can the agent use the Sentinel MCP server with its own identity? | **No**: the MCP server's tools need a signed-in user (401 otherwise). The agent reads the lake with its own identity through Graph advanced hunting instead ([01](docs/experiments/01-app-only-lake-access.md)) |
| Can "Analytics first, lake when needed" be decided in code? | **Yes**: the router and `expand_to_lake`, unit-tested and traced; the agent rebuilt XYZ001 from 8 sources, each fact from the right tier ([03](docs/experiments/03-cross-source-investigation.md)) |
| What does it cost, how long does it take? | **$0.001–0.014 of model tokens** per investigation at public list price; **17 s** (Analytics only) **to 4 min** (many sources). Lake queries take most of the time; their cost depends on the GB read, to measure on real volumes ([04](docs/experiments/04-benchmark.md)) |
| What matters for production? | New lake data appears after ~90 min; Graph hunting looks back 30 days unless given a time range; lake queries take 3–10 s; runs need limits against the model's rate limit. All 46 findings in [GOTCHAS](GOTCHAS.md), consequences in [FINDINGS](docs/FINDINGS.md) |
| How good are the answers? | **Graded by code against expected facts:** all facts on incident, process and destination questions from the start; the account and cross-source questions went from 0.67 and 0.83 to **1.00 in every run** once the agent had two incident-type playbooks (skills), at the same or lower cost. Table descriptions alone didn't change the answers. Asked about a host or IP not in the data, it says "nothing found" (6/6); a lake row telling it to close the incident was reported, never obeyed (6/6). **On incident types without a playbook, recall fell to 0.69 and 0.00**: the lake expansion showed the first five matching tables by name, hiding the rare sources; fewest-hits-first and a general playbook raised them to 0.88 and 0.75 ([11](docs/experiments/11-unseen-incident-types.md)); ([06](docs/experiments/06-entity-mapping-tests.md), [07](docs/experiments/07-descriptions-and-skills.md), [10](docs/experiments/10-nothing-found-and-injection.md)) |
| Can five investigations run at once on 50k tokens per minute? | **Mixed questions, yes; heavy ones need more capacity.** Streamed model calls hid the rate limit (3 of 5 failed); calling the model without streaming and retrying made 5 of 5 complete. Five cross-source investigations at once: 1 of 5 at 50k (a response running past ~300 s fails to save), 5 of 5 at 250k ([09](docs/experiments/09-concurrent-investigations.md)) |
| Can the tools sit behind our own MCP server, without giving it the permissions? | **Yes**: the agent passes its own tokens to an MCP server on Azure Functions; same routing and cost, 18/18 benchmark runs; about 60 ms per tool call when warm, 8–11 s on a cold start ([05](docs/experiments/05-mcp-server.md)) |

**Phase 2, in progress** ([QUESTIONS](docs/QUESTIONS.md) Q2.2–Q2.5): answer quality done (above; an upper bound, as facts and
playbooks were written for this scenario); lake query cost measured on the billing meter on about
10 GB ($0.026 per full scan; an expansion pays for every lake-only table it counts, about $0.02 each here); 5 investigations at once (above); network isolation.

## Documents

| Document | Content |
|---|---|
| [PRD](docs/PRD.md) | Objectives, acceptance criteria, requirements, plan |
| [Decisions](docs/adr/README.md) | MCP or API, authentication, tier routing, agent framework, our MCP server, entity mapping and investigation guidance |
| [Gotchas](GOTCHAS.md) | Limits and quirks, with their status and source |
| [Questions](docs/QUESTIONS.md) | What the spike must answer, the status of each question, and the blocking unknowns |
| [Experiments](docs/experiments/README.md) | One file per experiment, numbered |
| [Findings](docs/FINDINGS.md) | The answers, with links to the evidence |
| [Retest plan](docs/RETEST-PLAN.md) | What to run again when a product changes |
| [Demo runbook](docs/DEMO-RUNBOOK.md) | How to show the results |
| [Benchmark results](eval/results/) | Per-run cost and latency (CSV) and reports |

## Run it yourself: tenant prerequisites and Sentinel setup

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

## Environment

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

## Repository layout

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

## Run the scripts, tests and benchmark

```bash
uv sync
azd env get-values > .env           # settings for the scripts
bash scripts/check.sh               # lint and every folder's unit tests, no Azure call
PYTHONPATH=services/mcp-server:scripts/test-data uv run python scripts/test-data/load_scenario.py   # see each folder's README
PYTHONPATH=services/mcp-server:eval uv run python eval/run_benchmark.py          # benchmark against the deployed agent
PYTHONPATH=services/mcp-server:eval uv run python eval/build_report.py <stamp>   # report from telemetry, ~5 min after the runs
```
