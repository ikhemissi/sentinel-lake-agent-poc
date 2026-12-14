# PRD — Sentinel Data Lake agent POC

**Status:** draft · **Date:** 2026-12-08, revised 2026-12-10 · **Decisions:** [docs/adr/](adr/README.md) · **Limits and quirks:** [GOTCHAS.md](../GOTCHAS.md)

## Goal

Show that an AI agent hosted in Microsoft Foundry can help SOC analysts investigate a Microsoft Sentinel incident end
to end. It reads recent data in the Sentinel Analytics tier and reaches Microsoft Sentinel data lake only when it has to,
and we can say what each investigation costs and how long it takes. The POC answers the customer's question "can we
let an agent reason over our long-retention security data, and at what price?" before they invest in a production
design.

Reference query, handled end to end by the demo:

> "Investigate the incident XYZ001 and show me the script which was used to trigger it"

## Users

| User | What they need from the POC |
|---|---|
| SOC analyst | Asks one question in plain language; gets the incident's story, the evidence (with the tier it came from) and the script, without writing KQL |
| SOC lead / security architect | Sees the cost and latency per investigation, the limits of each tier, and the identity and roles the agent needs |
| Platform engineer | Deploys the whole POC with one `azd up`, identity-only, in an EU region, and can tear it down |

## Objectives and acceptance criteria

| # | Objective | Accepted when |
|---|---|---|
| O1 | **Connectivity** | The Foundry agent runs Data exploration tools of the standard Sentinel MCP server (table discovery, `query_lake`) with an app-only identity. If it cannot, an API-based tool with the same interface replaces it, and an ADR says why. |
| O2 | **Tiered retrieval** | The agent queries the Analytics tier first and moves to the data lake only when the data is not there (outside retention, lake-only table) or the answer needs more detail or history. The routing decision is made in code, logged with its reason, and covered by unit tests; it is not left to the prompt. |
| O3 | **Cost and performance** | For each user query: LLM calls and tool calls (split by tier), input and output tokens and estimated LLM cost, latency per step and end to end, data scanned or returned per lake query (where exposed) and estimated lake query cost. A report (Markdown and CSV) covers 5 to 10 representative queries, each run several times, with min, median and max. |
| O4 | **Gotchas** | [GOTCHAS.md](../GOTCHAS.md) records limits and quirks as they are found: result size and rows, timeouts, pagination, KQL differences between tiers, table availability and latency per tier, authentication and RBAC, MCP tool schemas, throttling and errors. |

> **Revision 2026-12-10 (O1).** For tenants onboarded to Sentinel after 23 September 2026, the Data exploration
> collection (`query_lake`) answers `TenantNotFound`; the standard MCP path to the lake is the **Triage** collection
> (`RunAdvancedHuntingQuery`), and its resource app exposes no app roles. O1 is therefore checked against Triage, with
> Microsoft Graph advanced hunting as the API-based tool behind the same interface
> ([ADR-0001](adr/ADR-0001-mcp-or-api.md), [experiment 00](experiments/00-environment.md)).

## Requirements

| # | Requirement |
|---|---|
| R1 | **Identity:** service principal or managed identity only (managed identity or federated credential preferred); no On-Behalf-Of, no user token, no secret in code. App-only access to the Sentinel MCP server is checked first; if it is refused, it is a blocking gotcha and that path uses the API fallback. |
| R2 | **Language:** Python 3.11 or later. |
| R3 | **Agent framework:** Microsoft Agent Framework (Python), hosted in Foundry, behind a thin adapter so another framework can replace it. |
| R4 | **Observability:** Application Insights through OpenTelemetry; every agent run, LLM call and tool call is traced, with custom dimensions for tier, query, row count, latency and tokens. |
| R5 | **Deployment:** Terraform (azurerm, azapi) and `azd`, one command, in an EU region. |
| R6 | **Least privilege:** the exact roles of the agent's identity for the Analytics tier, the data lake and Foundry are documented; no Owner or Contributor at run time. |

## Test data

A synthetic generator produces a realistic scenario: suspicious PowerShell or script execution, then an alert, then
incident XYZ001. It uses the standard schemas (SecurityIncident, SecurityAlert, DeviceProcessEvents, SigninLogs, and
Syslog or CEF network logs). Recent events go to the Analytics tier; older or detailed events (including the script) go
only to the data lake, so the reference query has to reach the lake. Anonymized customer samples can replace the
generated data later, through the same loader.

## Deliverables

| Path | Content |
|---|---|
| `README.md` | Architecture (Mermaid), setup, deployment, how to run the demo |
| `docs/PRD.md` | This document |
| `docs/adr/` | MCP or API, authentication model, routing logic, agent framework |
| `infra/` | Terraform and the `azd` configuration |
| `services/`, `scripts/`, `eval/` | The agent and the MCP server (tools, tier router, telemetry); the scripts that load test data and check the services; the benchmark (layout since 2026-12-14, see the README) |
| `tools/datagen/` | The synthetic log generator and loader |
| `eval/` | The query set, the benchmark runner, the cost and latency report |
| `GOTCHAS.md` | Limits and quirks |
| `tests/` | Unit tests for the router and the tools; one end-to-end test of the reference query |

## Plan

Each step ends with the tests passing and [GOTCHAS.md](../GOTCHAS.md) updated; the spike stops and reports after each.

| Step | Work | Answers |
|---|---|---|
| 1 | Read the documentation; this PRD and the ADRs; list the blocking unknowns | O1 (feasibility), R1 |
| 2 | Infrastructure: Foundry project and model, Sentinel workspace with the lake tier turned on, the agent's identity and its roles | R5, R6 |
| 3 | Synthetic data generator and loader, per tier | Test data |
| 4 | Tools (MCP and API fallback, same interface), then the tier router | O1, O2 |
| 5 | The agent and its telemetry | R3, R4 |
| 6 | Benchmark and report | O3 |

## Out of scope

Production hardening, a user interface beyond a command line or a simple chat, multi-tenant setup and private
networking. The network paths used, and whether each endpoint is public or private, are documented as an open question
for the customer.
