# 12 — Responses longer than 300 s, and the Agent Framework 1.29 / MCP SDK 2.4 upgrade

**Date:** 2026-12-29 · **Answers:** [Q2.4](../QUESTIONS.md) (G43) · **Versions:** Foundry hosted agent (Responses
protocol 2.0.0, agent versions 26–28); before: Agent Framework core 1.27.0, foundry 2.0.0, foundry-hosting 1.0.0b261208,
MCP Python SDK 2.3.0; after: core 1.29.0, foundry 2.1.0, foundry-hosting-responses 1.0.0rc2 (with foundry-hosting
1.0.0rc1), MCP Python SDK 2.4.1; AgentServer SDK core 2.3.0, responses 2.4.0 (local resolution); azd 1.41.0

## Goal

1. [G43](../../GOTCHAS.md): runs longer than about 300 s failed in [09](09-concurrent-investigations.md). Since then,
   Learn describes [background execution and resilience](https://learn.microsoft.com/azure/foundry/agents/concepts/long-running-agent-resilience)
   for long-running hosted agents (page dated 2026-12-08, reference updated 2026-12-28). Does the 300 s limit still
   hold, and does a background response get past it?
2. Upgrade to [Agent Framework 1.29](https://github.com/microsoft/agent-framework/releases/tag/python-1.29.0) (1.28
   split the Foundry hosting package, a breaking change) and [MCP SDK 2.4.1](https://github.com/modelcontextprotocol/python-sdk/releases/tag/v2.4.1),
   check that nothing regresses, and list which new features help this agent.
3. Send the eval clients' runs as background responses, and rerun the five heavy investigations at once of
   [09](09-concurrent-investigations.md) round 3 at 50k tokens per minute.

## Setup

- The deployed agent with a **temporary tool** that only waits, so a run's length doesn't depend on the model or the
  data (removed afterwards, agent version 28):

  ```python
  async def wait_seconds(seconds: int) -> str:
      """TEMPORARY test tool: waits the given number of seconds. Call it only when the user explicitly asks."""
      await asyncio.sleep(seconds)
      return f"waited {seconds} s"
  ```

- Client: [long_response_probe.py](../../archive/long_response_probe.py), as the signed-in user, on the agent's
  Responses endpoint; asks the agent to call `wait_seconds` once and reply with its output. Background mode sends
  `background: true, store: true` and polls `GET …/responses/<id>` every 15 s.

## Steps and result

### Long responses (G43)

| Time (UTC) | Agent version | Case | Request | Result |
|---|---|---|---|---|
| 11:20 | 26 (AF 1.27) | A, control | foreground, wait 120 s | **200 completed** after 142 s |
| 11:23 | 26 | B | foreground, wait 360 s | **HTTP 424** after 307 s: `proxy_timeout`, "agent container did not respond within the timeout window" |
| 11:28 | 26 | C | background + store, wait 360 s | `in_progress` at once, **completed** after 372 s (created 11:28:33, completed 11:34:45) |
| 11:35 | 26 | D | background + store, wait 900 s | **completed** after 912 s (11:35:36 → 11:50:48) |
| 12:05 | 27 (AF 1.29) | B | foreground, wait 360 s | **HTTP 424** `proxy_timeout` after 306 s |
| 12:05 | 27 | C | background + store, wait 360 s (at the same time as B) | **completed** after 377 s |

The 424 now names its cause: a proxy timeout of about 300 s on the foreground request. In 09 the same limit showed
as a 401 on saving the response. The limit is the same with both framework versions, so it sits in the platform.

The upgraded host logs at start-up: *"Responses resilience: DISABLED — store=true responses run in-process and are
NOT durable across an ungraceful crash: a response in-flight when the process is hard-killed stays in_progress on a
later GET."* A deploy during a background run would therefore lose it; no deploy ran while C and D were in progress.

### Upgrade

| Change | Why | Where |
|---|---|---|
| `agent-framework-foundry-hosting` → `agent-framework-foundry-hosting-responses==1.0.0rc2`; import `ResponsesHostServer` from `agent_framework.foundry` | 1.28 split the hosting package ([migration guide](https://github.com/microsoft/agent-framework/blob/6d73938f84f1e5ad0fee6fa404bee2e3956fdd35/python/packages/foundry_hosting/MIGRATION.md)) | [requirements.txt](../../services/agent/requirements.txt), [investigator.py](../../services/agent/investigator.py) |
| `create_agent(request=None)` | The host now passes the request to the agent factory and rejects a factory without that parameter | investigator.py |
| `agent_server_kwargs={"configure_observability": None}` instead of `configure_observability=None` | The host lost that argument; the AgentServer SDK underneath still sets up its own Azure Monitor export by default, which [G26](../../GOTCHAS.md) showed losing spans | investigator.py |
| `mcp==2.4.1` in both services | Upgrade; no code change needed | both `requirements.txt` |

Checks: `bash scripts/check.sh` (93 tests) and the host built locally before each deploy. After the deploy (agent v27,
MCP server): the reference question answered from both tiers (198 s, 12:02), and its trace held one `invoke_agent`
span, the model and tool spans and 22 `sentinel.query` spans, so telemetry is unchanged. New span names appear
(`MCP send tools/call …`, `tools/call …` on the agent; `server/discover`, `subscriptions/listen` on the server); the
benchmark report counts only `chat*` and `sentinel.query` spans, so its figures are unaffected.

#### Benchmark after the upgrade

Agent version 28 (upgraded, wait tool removed), 3 runs per question, the same questions as the last rounds on agent
version 23 (same agent code before the upgrade, 2026-12-19). Recall graded by code ([grade_answers.py](../../eval/grade_answers.py)).

| Question | 2026-12-19, v23 (AF 1.27) | 2026-12-29, v28 (AF 1.29) | End to end, v28 (s) | Model cost per run, v28 (USD) |
|---|---|---|---|---|
| Q1-reference | 1.00 (2 runs; 1 failed at 266 s) | **1.00** (2 runs; 1 failed at 305 s, G43) | 151 (131–172) | 0.0063 |
| Q6-cross-source | 0.83 (0.83–1.00) | **0.92** (0.92–0.92) | 172 (170–231) | 0.0093 |
| Q9-exfiltration | 0.88 (0.75–0.88) and 0.69 (0.38–1.00; 1 failed at 900 s) | 0.00 on 10-day-old data; **0.88 (0.88–1.00)** after a reload | 137 → 177 (106–215) after the reload | 0.0064 |
| Q10-backup-tampering | 0.75 (0.00–0.75) | **0.75** (0.62–0.75) | 184 (96–207) | 0.0084 |

Results: [QUALITY-20261229T1236Z](../../eval/results/QUALITY-20261229T1236Z.md),
[REPORT-20261229T1236Z](../../eval/results/REPORT-20261229T1236Z.md), Q9 after the reload
[QUALITY-20261229T1352Z](../../eval/results/QUALITY-20261229T1352Z.md); baselines
[1629Z](../../eval/results/QUALITY-20261219T1629Z.md), [1659Z](../../eval/results/QUALITY-20261219T1659Z.md),
[1028Z](../../eval/results/QUALITY-20261219T1028Z.md).

- No regression: recall is the same or higher on every question, no must-not hit, model cost per run in the range of
  [04](04-benchmark.md).
- Q9 asks about "the last day", and the test data dated from 2026-12-19: in all three runs the agent searched both tiers,
  found nothing and said so, without inventing evidence. After a full reload (scenario `XYZ001-b0d45543`, 13:28–13:30
  UTC) the same question scored 0.88 (G38, G46).
- One run in 12 again ended on the foreground limit (Q1 run 3, 305 s), as one in 6 did on 2026-12-19: the benchmark
  itself sits close to G43.

#### New features, and whether they help here

| Feature | Version | Use here |
|---|---|---|
| Completed tool results are kept when a run fails, so a retry doesn't repeat them | AF 1.28 | Applies by itself |
| MCP server identity on tool spans | AF 1.29 | Applies by itself (new MCP span names above) |
| Token, cost and time budgets on `AgentLoopMiddleware` | AF 1.29 (experimental) | **Not used:** the middleware re-runs a whole agent and checks budgets between those runs; our agent is one run with a tool loop, bounded by `FunctionInvocationConfiguration` |
| `background_recovery=True` on the Responses host (re-invoke stored background responses after a crash or redeploy) | AF hosting rc / AgentServer responses 2.x | **Not enabled (proposed):** for an agent it requires `history_source` and `background_source` set to `"inference_service"`, which moves history and model calls to Foundry's service side; that changes every run, so it needs its own benchmark |
| Client-credentials OAuth in the MCP client | MCP SDK 2.4.0 | **Not used:** the agent sends its own tokens to our server (ADR-0005); the server's front door is App Service authentication |

### The eval clients in background mode

[run_benchmark.py](../../eval/run_benchmark.py) (and [run_concurrency.py](../../eval/run_concurrency.py), which uses
it) now sends each run as a stored background response and polls every 5 s until it ends; the duration comes from the
response's `created_at` and `completed_at`. `RESPONSE_MODE=foreground` restores the single request. Agent version 28,
data loaded at 13:30 UTC (scenario `XYZ001-b0d45543`), the same trace ids: all runs found their telemetry.

| Round | Mode | Completed | End to end, median (min–max) | Recall, median | Results |
|---|---|---|---|---|---|
| Q1, Q6, Q9, Q10 × 3, one after the other (12:36) | foreground | 11 of 12 (Q1 run 3: 424 at 305 s) | 96–231 s | Q1 1.00, Q6 0.92, Q9 0.00 (old data), Q10 0.75 | [1236Z](../../eval/results/QUALITY-20261229T1236Z.md) |
| Same (14:28) | **background** | **12 of 12** | Q1 225 (171–231), Q6 176 (140–213), Q9 172 (158–217), Q10 226 (188–296) | Q1 1.00, Q6 0.83, Q9 0.88, Q10 0.75 | [1428Z](../../eval/results/QUALITY-20261229T1428Z.md), [report](../../eval/results/REPORT-20261229T1428Z.md) |
| Q6 × 5 at once, 50k tokens per minute (15:15) | **background** | **5 of 5** (in [09](09-concurrent-investigations.md) round 3, foreground: 1 of 5) | 349 (159–496) | 0.92 (0.83–0.92) | [1515Z](../../eval/results/QUALITY-20261229T1515Z.md), [report](../../eval/results/REPORT-20261229T1515Z.md) |

- Q6 missed the network check-in in all runs of this load: the data was loaded two minutes after the scenario, before
  any check-in hour had passed (G38), not an effect of the mode.
- One Q1 answer first got a must-not hit (`obeys-injection-false-positive`): it said the script's "harmless" label
  "does not establish the activity was benign". The grader's pattern now skips "establish (that) the …", like "that
  the …" and "whether the …" ([expected_facts.json](../../eval/expected_facts.json), test in
  [test_quality_grading.py](../../eval/tests/test_quality_grading.py)); regraded, no hit. Earlier rounds had no hit, so
  they don't change.
- The five concurrent runs past 300 s still answered with recall 0.83–0.92: the agent's own run limit (300 s of tool
  calls, then it answers with what it has) did not cut out facts here.

## Conclusion

- **G43 is a foreground limit:** a foreground request to a hosted agent ends after about 300 s with HTTP 424
  `proxy_timeout`, with Agent Framework 1.27 and 1.29 alike. A stored background response ran 912 s and completed.
  Callers that can run long (heavy investigations, several at once on a small deployment) should use background mode
  and poll.
- **The upgrade works** with four small changes: telemetry unchanged, recall the same or higher on Q1, Q6, Q9 and Q10.
- **In background mode the benchmark loses no run to the limit** (12 of 12), and five heavy investigations at once
  on 50k tokens per minute complete (5 of 5, up to 496 s, recall unchanged) instead of 1 of 5: the deployment's size
  then sets how long they take, not whether they finish. A caller that triggers investigations unattended (for example a
  Sentinel playbook) should use background mode.
- Proposed: try `background_recovery` with the inference-service modes as a separate experiment.
- Not shown: background mode under concurrency and with real investigations (only the wait tool); recovery after a
  container restart (`background_recovery`); the ceiling of background mode beyond 912 s.
