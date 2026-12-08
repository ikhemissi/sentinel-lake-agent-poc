# Sentinel Data Lake agent POC: a Foundry hosted agent investigating incidents through the Sentinel MCP server

**Question:** Can a Foundry hosted agent, with app-only identity, investigate Sentinel incidents through the standard Sentinel MCP server, querying the Analytics tier first and the Data Lake only when needed, and at what cost and latency per query?

**Time box:** Step by step; stop and report after each step · **Status:** in progress

## The setup

A SOC analyst asks the agent a question. The agent is a Microsoft Agent Framework agent hosted in Microsoft Foundry,
and every call it makes uses its own Entra identity (app-only, no user token, no secret). A tier router in its code
sends each query to the Analytics tier first (Log Analytics query API) and to the data lake only when needed, through
the Sentinel MCP server (or, if that refuses app-only tokens, the lake KQL REST API). Every run, model call and tool
call is traced in Application Insights. Planned, step 1 ([decisions](docs/adr/README.md)):

```mermaid
flowchart LR
    analyst(["SOC analyst"]) -->|"Foundry Responses API"| agent["Hosted agent<br/>(Agent Framework, tier router)"]
    agent -->|"agent identity"| model["Foundry model"]
    agent -->|"agent identity · Log Analytics Reader"| analytics["Analytics tier<br/>(Log Analytics query API)"]
    agent -->|"agent identity · Security Reader"| mcp["Sentinel MCP server<br/>(Data exploration: query_lake)"]
    agent -.->|"fallback, agent identity"| lakeapi["Lake KQL REST API"]
    mcp --> lake["Sentinel data lake"]
    lakeapi -.-> lake
    agent -->|"OpenTelemetry"| appi["Application Insights"]
```

## Key findings

TODO: once the first experiments are done, one line per question (a table), and a diagram of the most important
behaviour when it helps (a `sequenceDiagram`).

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
