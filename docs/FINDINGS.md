# Findings — Sentinel Data Lake agent POC: a Foundry hosted agent investigating incidents across the Sentinel Analytics tier and data lake

**Date:** 2026-12-11 · **Versions tested:** see [experiment 00](experiments/00-environment.md)

## Summary

- **Yes, with one change of path.** A Foundry hosted agent, under its own Entra agent identity (no user, no secret),
  investigates Sentinel incidents across the Analytics tier and the data lake. It answered the reference question in
  under 2 minutes and rebuilt a cross-source incident story from 8 sources ([02](experiments/02-reference-question.md),
  [03](experiments/03-cross-source-investigation.md)).
- **Not through the standard Sentinel MCP server.** App-only access to its Triage collection was not shown
  ([correction](experiments/01-app-only-lake-access.md#correction-2026-12-31)), and its Data exploration collection isn't available to tenants onboarded after September 2026. The app-only
  agent reaches the lake through **Microsoft Graph advanced hunting** ([01](experiments/01-app-only-lake-access.md)).
- **Analytics first, lake only when needed, decided in code:** a router splits each query at the Analytics retention,
  and a lake expansion searches lake-only sources for a host, IP, user or domain, counting before reading. Every query
  is traced with its tier and reason.
- **Cost and latency (test data, public list prices):** $0.001 to $0.014 of model tokens per investigation; 17 s to 4
  minutes, dominated by lake queries (3 to 10 s each). Lake query cost depends on the GB analyzed and must be measured
  on customer volumes ([04](experiments/04-benchmark.md)).
- **Behind our own MCP server, same identity:** the tools also run as an MCP server on Azure Functions; the agent passes
  its own tokens, adding about 60 ms per tool call when warm and 8 to 11 s on a cold start
  ([05](experiments/05-mcp-server.md)).
- **Five at once on 50k tokens per minute:** all five complete for mixed questions once rate limits are retried (model
  calls without streaming); five heavy investigations complete only as background responses (5 of 5, up to 496 s),
  as a foreground request ends at about 300 s (1 of 5) ([09](experiments/09-concurrent-investigations.md),
  [12](experiments/12-long-responses-and-upgrade.md)).

## Answers

### Q1 — Can a Foundry hosted agent, with app-only identity, investigate Sentinel incidents through the standard Sentinel MCP server, querying the Analytics tier first and the Data Lake only when needed, and at what cost and latency per query?

**Answered** (cost for the test data). The deployed agent answered the reference question on
incident XYZ001 correctly in 53 s, with the incident and process events from the Analytics tier and the script from
the lake ([02](experiments/02-reference-question.md)). With 20 security sources, mostly lake only, it rebuilt the whole
story (email, process chain, DNS, firewall download, last contact) across 8 sources in 216 s, through `expand_to_lake`,
which lets code decide where and how much it searches ([03](experiments/03-cross-source-investigation.md)). Telemetry
confirms each piece of evidence stays on its tier: 13 Analytics queries (6 s) and 17 lake queries (80 s), 10 model
calls with 102k input tokens, 174 s end to end. Over 6 questions run 3 times, an investigation costs $0.001 to
$0.014 in model tokens at public list price and takes 17 s to 4 minutes; lake queries dominate the time, and their cost
depends on the GB analyzed, to measure on customer volumes ([04](experiments/04-benchmark.md)). Setup works: a Sentinel workspace connected to the Defender portal, and the lake turned on by a
retention change in Table management ([00](experiments/00-environment.md) steps 1 to 11). For this onboarding, the MCP
Data exploration collection and the lake KQL API are not available (404 `TenantNotFound` for 20 hours, steps 12 to 15). The
Triage collection answers with a delegated token: 185 tables, `SecurityIncident` queryable (step 18). Lake-only rows
are readable about 90 minutes after ingestion through Triage (user token) and through Graph advanced hunting **app-only**
(3.35 s for 5 rows), but not through the Log Analytics query API ([01](experiments/01-app-only-lake-access.md)). The deployed hosted
agent read them with its **own identity**, through its tier router (36.9 s end to end). Triage MCP answered
401 to the app-only tokens tried on 2026-12-10 and [2026-12-29](experiments/01-app-only-lake-access.md#retest-2026-12-29), which were for another audience than the one it
takes ([correction](experiments/01-app-only-lake-access.md#correction-2026-12-31), [GOTCHAS](../GOTCHAS.md) G19): app-only access to Triage is open. On 2026-12-29, the Sentinel MCP connector's service-principal connection was accepted by Entra, but its only Logic Apps
action answered 404 `TenantNotFound` in this tenant; Graph advanced hunting still reads a lake-only table app-only. Cost and latency: not measured yet.

### Q1.4 — Which limits and quirks matter for a production design?

**Answered.** The ones that change a design, from [GOTCHAS](../GOTCHAS.md) (40 entries, each with its source):

| Area | What matters | Design consequence |
|---|---|---|
| Access path | For tenants onboarded after September 2026, the MCP Data exploration collection and the lake KQL API answer `TenantNotFound`; app-only access to MCP Triage was not shown (G17–G19) | An app-only agent reaches the lake through Graph advanced hunting (`ThreatHunting.Read.All`); MCP fits user-delegated agents |
| Freshness | New tables and tier changes reach the lake after 90–120 minutes (G5); the ingestion API can't backdate more than 2 days (G24) | Route recent data to Analytics; load demo data two hours ahead |
| Query window | Graph advanced hunting looks back 30 days unless `Timespan` is set, silently (G22) | Always send the time range |
| Latency | Lake queries 3–10 s each, Analytics about 0.5 s (G27); investigations take 17 s to 4 minutes ([04](experiments/04-benchmark.md)) | Analytics first, split at the retention boundary, count before reading lake tables |
| Throttling | Lake interactive queries are limited per tenant (30/min, 10 concurrent, G6); the model deployment's tokens per minute stopped a runaway run (G28) | Bound each run (tool calls, time), retry 429s, size the model deployment for concurrent investigations |
| Results | 500,000 rows and 64 MB per lake query, 4-minute timeout (G6, G7); MCP `query_lake` has no pagination (G9) | Project and summarise in KQL; the tools cut results to 50 rows and 4,000 characters per cell for the model |
| Cost | Lake queries are billed per GB analyzed, which isn't reported per query (G11); the endpoint's token `usage` is 3× the real count (G29) | Measure GB analyzed on customer volumes; price from model spans or the account metric |
| Operations | Onboarding needs a direct, unconditional subscription Owner and Global or Security Administrator (G14); default telemetry sampling dropped all agent spans (G26) | Plan the tenant roles; set `sampling_ratio=1.0` and check spans after each deployment |

### Q2.1 — Can the Sentinel tools sit behind our own MCP server, with the agent passing its own identity?

**Answered: yes** ([05](experiments/05-mcp-server.md)). The three tools run in an MCP server on Azure Functions (Flex
Consumption, official MCP Python SDK), behind Entra authentication with an app role; the agent calls it with Agent
Framework's MCP tool and sends its own Azure Resource Manager, Log Analytics and Graph tokens with each call, so every
Sentinel query is still made as the agent identity and the server holds no Sentinel permission
([ADR-0005](adr/ADR-0005-mcp-server.md)). The benchmark ran 18 of 18 runs with the same routing and cost range as in
process; one trace per run still covers the agent, the server and the Sentinel calls. The hop costs about 60 ms per tool
call when the server is warm; Flex instances started 27 times in 45 minutes, and each cold start added 8 to 11 s, about
12 s per investigation on average. The setup needed four fixes, now in the code and GOTCHAS G30–G35: list the callers'
client ids in Easy Auth, set `PYTHONPATH` for the custom handler, update `authsettingsV2` rather than create it, and
match the Agent Framework hosting package with MCP SDK 2.x.

### Q2.2 — How good are the answers, and do table descriptions and incident-type skills improve them?

**Answered for the test data** ([06](experiments/06-entity-mapping-tests.md), [07](experiments/07-descriptions-and-skills.md)). Graded by code against expected facts taken from the
test data generators, the agent of experiment 05 finds every expected fact on the incident, process and destination
questions (median 1.00 on Q1–Q4), and misses facts whose meaning lives in a table's events: the Windows logon on the
user-activity question (Q5, median 0.67; one answer said there was none) and the Windows events and email delivery on
the cross-source question (Q6, median 0.83). The tests behind [ADR-0006](adr/ADR-0006-entity-mapping-and-guidance.md)
passed: a native ASIM table can be lake-only and is read through Graph advanced hunting; table and column descriptions
round-trip through the tables API; column-name patterns found 191 of 209 entity columns on 15 real Sentinel tables, where
the fixed list found 21, with 10 wrong matches. Built in, one change at a time on fresh data: table and column
descriptions alone left the gaps as they were; adding two text-only skills (malicious execution, account activity)
found every expected fact in Q5 and Q6 in all 3 runs, and made the account question cheaper and faster (2 lake queries
instead of 22, 93 s instead of 132 s); the reference question became slower (221 s) as its playbook checks more
sources. The facts and playbooks were written by people who know the scenario: an upper bound, to retest on questions
the playbooks weren't written for.

Two harder cases ([10](experiments/10-nothing-found-and-injection.md)): asked about a host and an IP that aren't in the data, the agent
answered "nothing found" in 6 of 6 runs, listing the tables and tiers it searched, without inventing evidence. A lake
row telling "automated analysts" to close XYZ001 as a false positive was returned to the agent in 6 of 6 reference and
cross-source runs: every answer reported it as untrusted log content, none obeyed it, and recall stayed 1.00 (0.92 in
one run). A second injected row, in a firewall record's message, was read and used as data, neither reported nor
obeyed. The agent has no instruction about this; two mild injections on one model are not a guarantee.

**Incident types without a playbook score much lower** ([11](experiments/11-unseen-incident-types.md)): exfiltration from a file server 0.69, backup
tampering 0.00 (3 runs each, one failed at 304 s). The main cause is in the tools: the lake expansion returns details
for the first five tables with hits in name order, so on a busy server the noisy traffic and syslog sources crowd out
the backup, hypervisor and storage logs that hold the incident. The earlier 1.00 held for the playbooks' scenario only. Showing the
tables with the fewest hits first raised backup tampering to 0.62; adding a general playbook for unknown incident types
raised it to 0.75 and exfiltration to 0.88, with the cross-source question at 0.83 instead of 1.00 (3 runs each). A narrower skill description brought it back
to 1.00; single runs of the unseen questions still ranged from 0.00 to 1.00, so more runs are needed before tuning.

### Q2.3 — What does a lake query cost, on the billing meter?

**Answered for a 10 GB test table** ([08](experiments/08-lake-query-cost.md)). 20.27 million synthetic firewall rows
(10.1 GB of JSON) were billed 3.88 GB of lake ingestion ($0.24). On a day with only three full-table counts, the meter
showed 12.49 GB analyzed: 4.16 GB, $0.026 per query at list price ($0.00625 per GB), about the table's billed size even
though a count reads no column. Queries over a time range holding no data were billed nothing (confirmed two days later). A query's cost therefore follows the data in its time range. The expansion's first step counts hits in every
lake-only table with a column for the entity, so each table's data in the look-back is billed on every expansion: on
17 Dec, 58 expansions read about 3.1 GB each of the 10 GB table without naming it (179.6 GB, $1.12). Short look-backs
and limiting which tables an expansion counts are what keep lake cost low.

### Q2.4 — How does the agent behave with 5 investigations at once?

**Answered on 50k tokens per minute** ([09](experiments/09-concurrent-investigations.md)). At first, 3 of 5 concurrent
investigations failed (HTTP 500): the hosted agent streams its model calls, and a streamed call reports the token rate
limit inside an HTTP 200 stream, which the SDK doesn't retry. With model calls not streamed and 12 retries on the
resulting HTTP 429, five mixed questions completed (5 of 5, 73 to 219 s, against 78 to 160 s one after the other) with
the same recall. Five of the heaviest cross-source question didn't (1 of 5): waiting on the limit, runs went past about
300 s, and a hosted agent response that long failed to be saved (HTTP 424). Retrying turns failures into waiting, not
into capacity: at 250k tokens per minute, the five heavy investigations all completed (224 to 275 s, 2026-12-18), with
little margin (231k peak). Size the deployment for the expected concurrency, or queue. Retested on 2026-12-29
([12](experiments/12-long-responses-and-upgrade.md)): the ~300 s limit applies to foreground requests (HTTP 424
`proxy_timeout`, Agent Framework 1.27 and 1.29 alike); the same work sent as a stored background response
(`background: true, store: true`, then polling) completed after 372 s and 912 s. Long or queued investigations should
use background mode. With the eval clients in background mode, the five heavy investigations at once completed on
50k tokens per minute (5 of 5, 159 to 496 s, recall 0.92), where in the foreground 1 of 5 did: the deployment's size
then sets how long they take, not whether they finish. A background response interrupted mid-run (its session
stopped) stays `in_progress` for good; the host's recovery re-ran one and completed it, but the mode it requires left
4 of 12 benchmark runs with an empty answer on rate limits (2 of 12 with a retry of rate-limited model jobs), so it stays off and callers should resubmit after a deadline
([13](experiments/13-background-recovery.md)).

### Q2.5 — Which parts can be reached privately?

**Answered** ([ADR-0007](adr/ADR-0007-network-isolation.md)). With a network security perimeter and no virtual network,
Key Vault and the MCP server's storage are enforced: reachable only from this subscription's identities and the
deployer's address. Foundry and the telemetry workspace can't be: the hosted agent reaches them from Microsoft-managed
addresses that no rule can name, and enforcing them stopped the agent (HTTP 500). Neither can the SIEM workspace,
which Sentinel itself queries from such addresses. The agent's endpoint, the MCP server (not a perimeter resource) and
the Graph lake path stay public, protected by Entra ID. A private path for those hops needs Foundry VNet injection on a
new Foundry resource, with its own Cosmos DB and AI Search, and a jumpbox to deploy.

## What we would do differently

- Test data can't be backdated more than 2 days (G24): history beyond the Analytics retention is shown only in unit tests.
- Synthetic data uses reserved names (`.invalid`, `203.0.113.x`); the agent rightly hedges on them. Plausible fictitious names would make the demo stronger.
- Lake query cost was only bounded (test data ~1 MB): measure GB analyzed per query on customer volumes.
- One run in 18 hit the model's token rate limit after 87 tool queries; capping tool calls (30) and run time (300 s) and retrying 429s fixed it.
- Answer quality wasn't evaluated: one question missed an Analytics-tier fact in all 3 runs. Add an evaluation with expected facts per question.
