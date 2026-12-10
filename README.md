# Sentinel Data Lake agent POC: a Foundry hosted agent investigating incidents through the Sentinel MCP server

**Question:** Can a Foundry hosted agent, with app-only identity, investigate Sentinel incidents through the standard Sentinel MCP server, querying the Analytics tier first and the Data Lake only when needed, and at what cost and latency per query?

**Time box:** Step by step; stop and report after each step · **Status:** in progress

## The setup

A SOC analyst asks the agent a question. The agent is a Microsoft Agent Framework agent hosted in Microsoft Foundry,
and every call it makes uses its own Entra identity (app-only, no user token, no secret). A tier router in its code
sends each query to the Analytics tier first (Log Analytics query API) and to the data lake only when needed. For tenants
onboarded after September 2026, the standard MCP path to the lake is the Sentinel MCP **Triage** collection, which seems to take
user tokens only; the app-only agent uses Microsoft Graph advanced hunting, and Triage is measured beside it
([ADR-0001](docs/adr/ADR-0001-mcp-or-api.md)). Every run, model call and tool
call is traced in Application Insights. Planned, revised 2026-12-10 ([decisions](docs/adr/README.md)):

```mermaid
flowchart LR
    analyst(["SOC analyst"]) -->|"Foundry Responses API"| agent["Hosted agent<br/>(Agent Framework, tier router)"]
    agent -->|"agent identity"| model["Foundry model"]
    agent -->|"agent identity · Log Analytics Reader"| analytics["Analytics tier<br/>(Log Analytics query API)"]
    agent -->|"agent identity · ThreatHunting.Read.All"| graph["Graph advanced hunting<br/>(runHuntingQuery)"]
    agent -.->|"comparison, delegated token"| mcp["Sentinel MCP server<br/>(Triage: RunAdvancedHuntingQuery)"]
    graph --> lake["Sentinel data lake tier"]
    mcp -.-> lake
    agent -->|"OpenTelemetry"| appi["Application Insights"]
```

## Key findings

| Question | Answer so far |
|---|---|
| Q1.1 Sentinel MCP with app-only identity | For integrated-onboarding tenants, only the **Triage** collection serves the lake; it works with a user's token, and its resource app has no app roles (app-only unlikely, test pending) |
| Q1.2 Tier routing | Not tested yet |
| Q1.3 Cost and latency | Not measured yet |
| Q1.4 Limits and quirks | Data exploration and the lake KQL API answer `TenantNotFound` for integrated-onboarding tenants; see [GOTCHAS](GOTCHAS.md) G17 to G19 |

The answers to every question, with the evidence: **[docs/FINDINGS.md](docs/FINDINGS.md)**.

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

## Environment

The infrastructure is one Terraform root (`infra/`), one file per part, built from the modules in `infra/modules/`. azd runs the steps of `infra/hooks/<event>/` around it (state backend before, configuration after, a clean teardown).

```bash
az login && azd auth login
azd env new sentinel-lake-poc --location francecentral
azd env set RESOURCE_TAGS "key=value,key=value"   # tags your tenant's policies require, if any
azd hooks run preprovision                        # remote state backend: once before the first preview
azd provision --preview                           # read the plan
azd up                                            # provision, then deploy the services
```

Later changes: `azd provision --preview`, read the plan, then `azd provision`.

Tear it down when the spike ends: `azd down --purge`.

## Run the experiments' code

```bash
uv sync
uv run python src/<script>.py
```
