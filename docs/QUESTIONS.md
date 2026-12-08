# Questions

| # | Question | Experiments | Status |
|---|---|---|---|
| Q1 | Can a Foundry hosted agent, with app-only identity, investigate Sentinel incidents through the standard Sentinel MCP server, querying the Analytics tier first and the Data Lake only when needed, and at what cost and latency per query? | — | open |
| Q1.1 | Does the Sentinel MCP server accept app-only tokens (managed identity or service principal), and which roles does the identity need? ([PRD](PRD.md) O1, R1, R6) | — | open |
| Q1.2 | Can the tier routing (Analytics first, lake only when needed) be decided in code, logged and tested? (O2) | — | open |
| Q1.3 | What does an investigation cost (LLM, tool calls, lake query) and how long does it take, per step and end to end? (O3) | — | open |
| Q1.4 | Which limits and quirks matter for a production design (result size, timeouts, KQL differences, latency per tier, throttling)? (O4) | — | open |

Status: `open`, `answered`, `partly answered`, `unanswered` (with what blocked it).

## Blocking unknowns (step 1, 2026-12-08)

Found in the documentation review; each is checked by an experiment before the step that depends on it.

| # | Unknown | Blocks | Check | If it fails |
|---|---|---|---|---|
| U1 | Does the Sentinel MCP server accept an app-only token (managed identity or agent identity), and with which audience? ([ADR-0002](adr/ADR-0002-authentication.md) B3, B4) | O1 over MCP | Experiment 01: a managed identity with Security Reader calls `list_sentinel_workspaces` and `query_lake` | Lake through the KQL REST API, recorded as a blocking gotcha |
| U2 | Which role lets a service principal or managed identity query the lake through the KQL REST API? (B6) | The fallback | Experiment 01, same identity | Ask Microsoft support / the product group through the account team |
| U3 | Are Foundry hosted agents available in an EU region that has the Sentinel data lake? ([ADR-0004](adr/ADR-0004-agent-framework.md) D4) | Step 2 | Check the portal and the CLI in `francecentral`, then `swedencentral` | Another EU region in the intersection |
| U4 | Can the tenant used onboard the Sentinel data lake (Defender portal, direct subscription Owner, Global or Security Administrator) and assign Security Reader to the agent identity? (G2, G14) | Step 2 | Check with the tenant administrator | A tenant where we hold those rights |
| U5 | Can synthetic rows go to the standard tables (SecurityIncident, DeviceProcessEvents, …) in each tier? (G12) | Step 3 | Experiment 02 | `_CL` tables with the standard columns, and an analytics rule for the real incident |
