# Questions

| # | Question | Experiments | Status |
|---|---|---|---|
| Q1 | Can a Foundry hosted agent, with app-only identity, investigate Sentinel incidents through the standard Sentinel MCP server, querying the Analytics tier first and the Data Lake only when needed, and at what cost and latency per query? | — | open |
| Q1.1 | Does the Sentinel MCP server accept app-only tokens from the hosted agent's agent identity (Entra Agent ID), and which roles does the identity need? ([PRD](PRD.md) O1, R1, R6) | [00](experiments/00-environment.md) | partly answered: for integrated-onboarding tenants only the Triage collection serves the lake; its resource app has no app roles, so app-only is unlikely (to test in 01) |
| Q1.2 | Can the tier routing (Analytics first, lake only when needed) be decided in code, logged and tested? (O2) | — | open |
| Q1.3 | What does an investigation cost (LLM, tool calls, lake query) and how long does it take, per step and end to end? (O3) | — | open |
| Q1.4 | Which limits and quirks matter for a production design (result size, timeouts, KQL differences, latency per tier, throttling)? (O4) | — | open |

Status: `open`, `answered`, `partly answered`, `unanswered` (with what blocked it).

## Blocking unknowns (step 1, 2026-12-08; revised 2026-12-10)

Found in the documentation review; each is checked by an experiment before the step that depends on it.

| # | Unknown | Blocks | Check | If it fails |
|---|---|---|---|---|
| U1 | Does the Sentinel MCP **Triage** collection accept a token of the hosted agent's agent identity (Entra Agent ID)? Its resource app exposes only the delegated scope `SentinelPlatform.DelegatedAccess` (G19) ([ADR-0001](adr/ADR-0001-mcp-or-api.md) A5) | O1 over MCP | Experiment 01: the agent identity calls `RunAdvancedHuntingQuery` | Lake through Graph `runHuntingQuery` (app-only, `ThreatHunting.Read.All`), recorded as a blocking gotcha |
| U2 | Does Graph `runHuntingQuery` with the agent identity (`ThreatHunting.Read.All`) return the same Sentinel tables as Triage, including lake-only data? ([ADR-0001](adr/ADR-0001-mcp-or-api.md) A7, A8) | The app-only lake path | Experiment 01: query `LakeProbe_CL` with both | Ask Microsoft support / the product group through the account team |
| U3 | Are Foundry hosted agents available in an EU region that has the Sentinel data lake? ([ADR-0004](adr/ADR-0004-agent-framework.md) D4) | Step 2 | Check the portal and the CLI in `francecentral`, then `swedencentral` | Another EU region in the intersection |
| U4 | Can the tenant used onboard the Sentinel data lake (Defender portal, direct subscription Owner, Global or Security Administrator) and assign Security Reader to the agent identity (Privileged Role Administrator or Global Administrator)? (G2, G14) | Step 2 | Read-only checks: Resource Graph for the Sentinel solution and `Microsoft.SentinelPlatformServices/sentinelplatformservices`, the signed-in user's Entra roles and direct subscription roles | A tenant where we hold those rights |
| U5 | Can synthetic rows go to the standard tables (SecurityIncident, DeviceProcessEvents, …) in each tier? (G12) | Step 3 | Experiment 02 | `_CL` tables with the standard columns, and an analytics rule for the real incident |
| U6 | Does Triage `RunAdvancedHuntingQuery` read the built-in lake tier? The documentation conflicts ([ADR-0001](adr/ADR-0001-mcp-or-api.md) A4) | O2 (lake when needed) | Lake-only table `LakeProbe_CL`: query its rows through Triage ([00](experiments/00-environment.md) step 19) | Lake unreachable by MCP for this onboarding; record as unanswered with the evidence |

### Resolved

| # | Answer | Evidence |
|---|---|---|
| U3 | Yes: francecentral supports the Sentinel data lake and Foundry Agent Service | [00](experiments/00-environment.md) setup |
| U4 | Yes, with Global Administrator (PIM) and a direct Owner role on the subscription. The lake is turned on by a retention change in Table management, not by a separate setup | [00](experiments/00-environment.md) steps 1 to 11 |
