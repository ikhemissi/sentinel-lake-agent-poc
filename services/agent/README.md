# Agent: the Sentinel investigation agent

A Microsoft Foundry **hosted agent**, built with Microsoft Agent Framework (Python). It answers an analyst's questions
about Sentinel incidents. It doesn't query Sentinel itself: its tools are those of the [MCP server](../mcp-server), which
it calls with **its own identity's tokens**.

## What it does

1. The analyst's question reaches the agent through the Foundry Responses endpoint.
2. The model reads short instructions ([`INSTRUCTIONS`](investigator.py)) and the name and description of each skill.
   When the incident matches a skill, it loads that playbook first (`load_skill`).
3. It calls the MCP server's tools (`list_tables`, `run_query`, `expand_to_lake`) as often as needed, within 30 tool
   calls and 300 seconds per run, and writes the answer, saying for each fact which tier it came from.

## Why it is built this way

| Choice | Why | Record |
|---|---|---|
| Hosted agent, its own Entra **agent identity**, no user token or secret | The agent investigates on its own; every query is attributable to it | [ADR-0002](../../docs/adr/ADR-0002-authentication.md) |
| Tools in a separate MCP server, called with the agent's own tokens | Other agents and clients reuse the tools; the server holds no Sentinel permission | [ADR-0005](../../docs/adr/ADR-0005-mcp-server.md) |
| Investigation playbooks as **skills**, text only | Each kind of incident gets its procedure without growing the prompt; analysts edit markdown; skills raised the share of expected facts found from 0.67/0.83 to 1.00 on the account and cross-source questions | [ADR-0006](../../docs/adr/ADR-0006-entity-mapping-and-guidance.md), [experiment 07](../../docs/experiments/07-descriptions-and-skills.md) |
| Run limits (30 calls, 300 s) | One unbounded run looped 87 queries into the model's rate limit; a foreground request has about 300 s in total (a background response doesn't, [experiment 12](../../docs/experiments/12-long-responses-and-upgrade.md)) | [experiment 04](../../docs/experiments/04-benchmark.md), G28, G43 |
| Model calls **without streaming**, 12 retries on 429 | Streamed, a rate limit arrives inside an HTTP 200 stream and isn't retried: 3 of 5 concurrent runs failed; without streaming, 5 of 5 completed | [experiment 09](../../docs/experiments/09-concurrent-investigations.md), G42 |
| Telemetry with the agent identity, every span kept | Application Insights accepts only Entra-authenticated telemetry; the default sampler dropped all agent spans | G26 |

## Files

| File | Role |
|---|---|
| [investigator.py](investigator.py) | The agent: instructions, MCP tool with token headers, skills, run limits, telemetry, server start |
| [skills/](skills) | One folder per playbook (`SKILL.md`): `malicious-execution`, `account-activity`, and `unknown-incident-type` for everything else (experiment 11) |
| [requirements.txt](requirements.txt) | What the remote build installs (pinned: Agent Framework, hosting package, MCP SDK 2.x; G32) |
| [tests/](tests) | The skills load with valid names and descriptions; model calls go out without streaming |

To add a playbook: a new folder `skills/<name>/SKILL.md` with `name` (lowercase, hyphens, same as the folder) and
`description` in its front matter; no scripts (`script_extensions=()`, G37). Rerun the benchmark and the grading to see
its effect.

## Settings (set by azd, `azure.yaml`)

`FOUNDRY_PROJECT_ENDPOINT`, `FOUNDRY_MODEL`, `MCP_SERVER_URL`, `MCP_SERVER_AUDIENCE`,
`APPLICATIONINSIGHTS_CONNECTION_STRING`, `OTEL_SERVICE_NAME`; `TELEMETRY_SENSITIVE_DATA` (azd value, empty or `false`;
`true` only to diagnose a failed response: the telemetry then holds prompts and answers); `BACKGROUND_RECOVERY` (azd
value, default `false`; `true` re-runs background responses after their compute stops, but then rate-limited model calls
are resubmitted by the agent but 2 of 12 runs still ended without an answer at 50k tokens per minute, [experiment 13](../../docs/experiments/13-background-recovery.md), G49).

## Deploy, test, try

```bash
bash scripts/check.sh                                   # from the repository root: lint and tests
AZD_CONFIG_DIR=… azd deploy sentinel-investigator       # foreground (G25); the postdeploy hook grants the identity's roles
azd ai agent invoke sentinel-investigator "Investigate the incident XYZ001 and show me the script which was used to trigger it"
```

The postdeploy hook ([grant-sentinel-investigator.sh](../../infra/scripts/grant-sentinel-investigator.sh)) gives the agent
identity its roles, the Graph permission `ThreatHunting.Read.All`, the MCP server's app role, and adds it to the
server's allowed client applications. The identity exists only after deployment, so this can't be done in Terraform.
