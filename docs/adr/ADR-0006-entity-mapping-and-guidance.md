# ADR-0006 — Where entity mapping and investigation guidance live as tables and incident types grow

**Status:** accepted (2026-12-14, after experiments 06 and 07) · **Date:** 2026-12-11

## Context

`expand_to_lake` ([ADR-0003](ADR-0003-tier-routing.md), case B) searches the lake-only tables for a host, IP address,
user or domain. The tables it searches are discovered at run time from the workspace's table list, but the **column
names** that hold each kind of entity are a fixed list in code (`ENTITY_COLUMNS` in
[lake_expansion.py](../../services/mcp-server/sentinel_tools/lake_expansion.py)). How the tool searches (query shape, caps of 5 tables
and 20 rows, count before reading, check of the searched value) runs in the MCP server
([ADR-0005](ADR-0005-mcp-server.md)). When to expand, and what makes an investigation complete, is in the agent's
instructions.

The owner confirmed (2026-12-11) that the agent will investigate **several incident types**, and that the Sentinel
tables will keep growing with data from **other providers and appliances**. A fixed column list, or any file listing
tables, then needs an edit and a deployment for each new source. In experiment 04, the benchmark question about a
user's logons missed a Windows logon (event 4624 in `WindowsSecurityEvents_CL`, an Analytics table) in every run;
a likely cause (assumed) is that nothing tells the agent what that table's events mean.

| # | Assumption | Status | Evidence |
|---|---|---|---|
| F1 | ASIM query-time parsers (`_Im_<schema>`) are KQL functions; built-in parsers cover the sources Microsoft supports, custom sources need a parser added by hand | confirmed | [ASIM parsers](https://learn.microsoft.com/azure/sentinel/normalization-parsers-overview), [Manage parsers](https://learn.microsoft.com/azure/sentinel/normalization-manage-parsers) |
| F2 | Functions, built-in or custom, are not supported in KQL queries against the data lake, so query-time ASIM parsers don't work there | confirmed | [KQL queries on the lake](https://learn.microsoft.com/azure/sentinel/datalake/kql-queries) |
| F3 | Ingest-time normalization stores events in 12 native `ASim*` tables (or custom tables with an ASIM schema): Microsoft-owned parsers for supported sources, a DCR transformation otherwise | confirmed | [Ingest-time normalization](https://learn.microsoft.com/azure/sentinel/normalization-ingest-time) |
| F4 | A native `ASim*` table can be moved to the lake tier and read through Graph advanced hunting | confirmed | T1, [experiment 06](../experiments/06-entity-mapping-tests.md): `ASimNetworkSessionLogs` on `Auxiliary`, rows read through Graph after ~21 min |
| F5 | Table and column descriptions can be set on custom tables and are returned by the tables API | confirmed | T2, [experiment 06](../experiments/06-entity-mapping-tests.md); Microsoft tables also return standard column descriptions |
| F6 | Column-name patterns find the entity columns of our 20 security sources at least as well as the fixed list | confirmed | T3, [experiment 06](../experiments/06-entity-mapping-tests.md): 191/209 on 15 real tables (fixed list 21), 10 wrong matches; 23/23 on our sources |
| F7 | Agent Framework skills load progressively: names and descriptions in the system prompt, the body through a `load_skill` tool, resources through `read_skill_resource` | confirmed | `agent_framework/_skills.py` docstring, Agent Framework core 1.27 |

## Options considered

| Criterion | A. Mapping file in the MCP server | C. Mapping config in the agent, sent to the server | **B. Read from Sentinel: ASIM tables, column-name patterns, table descriptions** |
|---|---|---|---|
| A new table needs | An edit and a server deployment | An edit and an agent deployment (new version, new evaluation) | Nothing, or a description written when the table is created |
| Maintained by | The server's owner | The agent's owner | Whoever adds the source to Sentinel, once |
| Other MCP clients (a second agent, VS Code) | Get it | Don't; each client carries a copy, and copies drift | Get it |
| Server stays generic | No | Yes | Yes |
| Safety | Column names are ours | Column names come from the client: the server must check them against the table's schema before they reach KQL | Column names come from the table's schema |
| Transport | — | A header or a hidden tool argument (never one the model sees); grows with the number of tables | — |
| New vendor tables | Only those listed | Only those listed | Automatic where names follow patterns or ASIM; a wrong match costs one count query |

## Decision

**Option B for the column mapping; agent skills for investigation guidance.** The three kinds of knowledge go to three
places:

| Knowledge | Where | How it grows |
|---|---|---|
| **How to expand**: tables, query shape, caps, check of the searched value | Code in the MCP server (unchanged) | A code change, tested without a model |
| **Which columns hold an entity** | Read from Sentinel by the server: (1) the `ASim*` tables by their standard ASIM column names, a published schema kept in code like any API contract; (2) other tables by column-name patterns (`*HostName`, `*Ip`/`*IpAddr`, `*User*`/`Account*`, `*Domain`/`Query*`/`*Url`); (3) exceptions through overrides the agent may send outside the model's view, checked by the server against the table's schema | Nothing per table, as long as names follow patterns or the source is normalized at ingestion |
| **Facts about a table** ("event 4624 is a logon") | The table's and columns' descriptions in Sentinel, read by the server with the table list and returned by `list_tables` and `expand_to_lake` | Written once, when the table is created |
| **When to expand and what makes an investigation complete**, per incident type (malicious execution, phishing, suspicious sign-in, …) | **Agent skills**, one per incident type, loaded when the incident matches (F7) | A new skill file, deployed and evaluated with the agent |
| Rules for every run: Analytics first, label each fact with its tier, quote exactly, never invent | The agent's system prompt, kept short | Rarely |

Skills hold text only: no scripts that query Sentinel (they would run in the agent's container and bypass the server).
A rule lives either in the system prompt or in a skill, never both.

## Why hard to reverse

Where table knowledge lives decides who must act when a source is added, and whether every MCP client gets the same
behaviour. Moving it later means migrating content and changing an operational process (source onboarding).

## Consequences

- Adding a source to Sentinel needs no change to the agent or the server; better results come from normalizing it at
  ingestion (ASIM) or writing table and column descriptions.
- `ENTITY_COLUMNS` becomes the ASIM column names plus patterns; the matcher is unit-tested on recorded table schemas.
- Pattern matching can pick a wrong column; counting before reading keeps the cost of a wrong match to one count query.
- The agent's eval runs each skill change three times and reports the `load_skill` rate, tokens and latency next to
  the facts found.
- Query-time ASIM parsers can serve the Analytics tier only (F2).

## Tests before building (answer-quality item, Q2.2)

| # | Test | If it fails |
|---|---|---|
| T1 | Move a native `ASim*` table to the lake tier, ingest rows, read them through Graph advanced hunting | ASIM covers the Analytics tier only; lake sources rely on patterns |
| T2 | Set a table and a column description on a custom table; read them back through the tables API | Table facts go into the skills instead |
| T3 | Run pattern detection on the 20 security sources; compare with the fixed list | Agent overrides (option C, checked by the server) become the main source, not the exception |

## Alternatives

- **Option A** (file in the server): rejected; every new table needs a server deployment, and the server stops being
  generic.
- **Option C** (config in the agent): kept only for overrides; as the main mapping it moves the deployment to the agent
  and leaves other MCP clients without it.
- **Query-time ASIM parsers only**: rejected for the lake (F2).
- **Everything in skills**, including column names: rejected; the model would build cross-table queries itself, the
  caps would become suggestions, and lake cost would no longer be bounded.
