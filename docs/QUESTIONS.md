# Questions

| # | Question | Experiments | Status |
|---|---|---|---|
| Q1 | Can a Foundry hosted agent, with app-only identity, investigate Sentinel incidents through the standard Sentinel MCP server, querying the Analytics tier first and the Data Lake only when needed, and at what cost and latency per query? | — | open |
| Q1.1 | Does the Sentinel MCP server accept app-only tokens from the hosted agent's agent identity (Entra Agent ID), and which roles does the identity need? ([PRD](PRD.md) O1, R1, R6) | [00](experiments/00-environment.md), [01](experiments/01-app-only-lake-access.md) | **not shown.** The 401 answers were for another token audience than the one Triage takes ([correction](experiments/01-app-only-lake-access.md#correction-2026-12-31)). The agent reads the lake with its own identity through Graph advanced hunting (`ThreatHunting.Read.All`); Triage MCP works with a user token |
| Q1.2 | Can the tier routing (Analytics first, lake only when needed) be decided in code, logged and tested? (O2) | [02](experiments/02-reference-question.md), [03](experiments/03-cross-source-investigation.md) | **answered: yes.** Router (split at the Analytics retention) and `expand_to_lake` (lake-only sources about an entity) in code, 32 unit tests, every query traced with tier and reason; checked on the deployed agent (run 5) |
| Q1.3 | What does an investigation cost (LLM, tool calls, lake query) and how long does it take, per step and end to end? (O3) | [04](experiments/04-benchmark.md) | **answered for the test data:** $0.001–0.014 model cost per investigation at list price; 17 s (Analytics only) to 4 min (cross-source); lake queries 3–10 s each dominate. Lake query cost per GB analyzed must be measured on customer volumes |
| Q1.4 | Which limits and quirks matter for a production design (result size, timeouts, KQL differences, latency per tier, throttling)? (O4) | [00](experiments/00-environment.md)–[04](experiments/04-benchmark.md) | **answered:** see [FINDINGS](FINDINGS.md) Q1.4 and [GOTCHAS](../GOTCHAS.md) (40 entries) |

### Phase 2 (from 2026-12-11): what phase 1 did not cover

| # | Question | Experiments | Status |
|---|---|---|---|
| Q2.1 | Can the Sentinel tools sit behind our own MCP server (Azure Functions), with the agent passing its own identity, and what does that add in latency and operations? ([ADR-0005](adr/ADR-0005-mcp-server.md)) | [05](experiments/05-mcp-server.md) | **answered: yes.** Agent identity tokens passed through; about 60 ms per call warm, 8–11 s on Flex cold starts |
| Q2.2 | How good are the answers, graded by code against expected facts per question, and do table descriptions and incident-type skills improve them ([ADR-0006](adr/ADR-0006-entity-mapping-and-guidance.md), tests T1–T3)? | [06](experiments/06-entity-mapping-tests.md), [07](experiments/07-descriptions-and-skills.md), [10](experiments/10-nothing-found-and-injection.md), [11](experiments/11-unseen-incident-types.md) | **answered for the test data; incident types without a playbook: 0.69 and 0.00, then 0.88 and 0.75 with fewest-hits-first tables and a general playbook ([11](experiments/11-unseen-incident-types.md))** ("nothing found" and a hidden instruction included, [10](experiments/10-nothing-found-and-injection.md)): descriptions alone changed nothing; with two incident-type skills, every expected fact in Q5 and Q6 in all runs (from 0.67 and 0.83), at the same or lower cost |
| Q2.3 | What does a lake query cost, measured on the billing meter, on a larger lake-only volume (about 10 GB)? | [08](experiments/08-lake-query-cost.md) | **answered for this table:** a full scan of 20.27 M rows billed 4.16 GB analyzed ($0.026, list); billed per GB of data in the time range, not per column; a range with no data billed nothing; each lake expansion is billed for every lake-only table it counts (~3.1 GB per expansion here) |
| Q2.4 | How does the agent behave with 5 investigations at once, on the same 50k tokens-per-minute deployment? | [09](experiments/09-concurrent-investigations.md) | **answered:** 3 of 5 failed until rate limits were retried (model calls without streaming); then 5 of 5 mixed questions completed, but only 1 of 5 of the heaviest, as a foreground request has about 300 s; at 250k tokens per minute, 5 of 5; as background responses, 5 of 5 heavy ones complete at 50k, up to 496 s ([12](experiments/12-long-responses-and-upgrade.md)) |
| Q2.5 | Which parts can be reached privately (private endpoints, virtual network), and which stay public? | [ADR-0007](adr/ADR-0007-network-isolation.md) | **answered:** a perimeter enforces Key Vault and the MCP storage; Foundry, the telemetry and SIEM workspaces can't be enforced (the hosted agent's and Sentinel's own calls come from Microsoft-managed addresses); the agent and MCP server hops stay public with Entra authentication |

Status: `open`, `answered`, `partly answered`, `unanswered` (with what blocked it).

## Blocking unknowns (step 1, 2026-12-08; revised 2026-12-10)

Found in the documentation review; each is checked by an experiment before the step that depends on it.

| # | Unknown | Blocks | Check | If it fails |
|---|---|---|---|---|
| U3 | Are Foundry hosted agents available in an EU region that has the Sentinel data lake? ([ADR-0004](adr/ADR-0004-agent-framework.md) D4) | Step 2 | Check the portal and the CLI in `francecentral`, then `swedencentral` | Another EU region in the intersection |
| U4 | Can the tenant used onboard the Sentinel data lake (Defender portal, direct subscription Owner, Global or Security Administrator) and assign Security Reader to the agent identity (Privileged Role Administrator or Global Administrator)? (G2, G14) | Step 2 | Read-only checks: Resource Graph for the Sentinel solution and `Microsoft.SentinelPlatformServices/sentinelplatformservices`, the signed-in user's Entra roles and direct subscription roles | A tenant where we hold those rights |
| U5 | Can synthetic rows go to the standard tables (SecurityIncident, DeviceProcessEvents, …) in each tier? (G12) | Step 3 | Experiment 02 | `_CL` tables with the standard columns, and an analytics rule for the real incident |

### Resolved

| # | Answer | Evidence |
|---|---|---|
| U3 | Yes: francecentral supports the Sentinel data lake and Foundry Agent Service | [00](experiments/00-environment.md) setup |
| U4 | Yes, with Global Administrator (PIM) and a direct Owner role on the subscription. The lake is turned on by a retention change in Table management, not by a separate setup | [00](experiments/00-environment.md) steps 1 to 11 |
| U2 | Yes, for an app registration: Graph `runHuntingQuery` with `ThreatHunting.Read.All` returns the lake-only rows, app-only. The agent identity too: the deployed agent read the lake-only rows (ADR-0002 B13) | [01](experiments/01-app-only-lake-access.md) |
| U6 | Yes: Triage `RunAdvancedHuntingQuery` returns lake-only rows, about 90 minutes after ingestion | [01](experiments/01-app-only-lake-access.md) |
| U1 | Open again ([correction](experiments/01-app-only-lake-access.md#correction-2026-12-31)): the 401 answers were for tokens of another audience, from an app registration and from the hosted agent's identity | [01](experiments/01-app-only-lake-access.md) |
