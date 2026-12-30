# 13 — Recovering a background response after its compute stops

**Date:** 2026-12-29 · **Answers:** [Q2.4](../QUESTIONS.md) (unattended runs) · **Versions:** Foundry hosted agent
(Responses protocol 2.0.0, agent versions 29–31); Agent Framework core 1.29.0, foundry-hosting-responses 1.0.0rc2;
AgentServer SDK on the platform: core 2.4.0, responses 2.5.0 (reported in the `x-platform-server` header); azd 1.41.0

## Goal

[Experiment 12](12-long-responses-and-upgrade.md) moved long runs to stored background responses, and the host warned
that they are *not durable*: a response in flight when its process stops stays `in_progress`. Learn describes
[resilient background execution](https://learn.microsoft.com/azure/foundry/agents/concepts/long-running-agent-resilience):
the host persists the input and re-runs the handler in a later process. Does it work for this agent, and what does it
change in its answers and cost?

## Setup

- **Switch:** `BACKGROUND_RECOVERY=true` (azd environment → `azure.yaml` → [investigator.py](../../services/agent/investigator.py)
  `hosting_options()`) sets `background_recovery=True` on the Responses host. The host accepts it only with
  `history_source="inference_service"` and `background_source="inference_service"`: the model service then keeps the
  conversation and runs the model calls as its own background jobs, instead of the host
  ([hosting migration guide](https://github.com/microsoft/agent-framework/blob/6d73938f84f1e5ad0fee6fa404bee2e3956fdd35/python/packages/foundry_hosting/MIGRATION.md), section 7).
  Our model client qualifies (`FoundryChatClient.STORES_BY_DEFAULT` is `True`).
- **Interruption:** `azd ai agent sessions stop <session>`. Per [Manage hosted sessions](https://learn.microsoft.com/azure/foundry/agents/how-to/manage-hosted-sessions),
  stopping a session ends its compute through the same shutdown sequence as a redeploy or a scale-in, keeps its
  files, and is not guaranteed to restart on its own.
- **Probe:** [interrupted_response_probe.py](../../archive/interrupted_response_probe.py): a background response that
  calls the temporary `wait_seconds` tool of experiment 12 for 240 s; the session is stopped 60 s in; the response is
  polled every 15 s; 60 s after the stop, a small request is sent to the same session (`agent_session_id` in the body,
  G47) to start it again.

## Steps and result

| Time (UTC) | Agent version | Recovery | Result |
|---|---|---|---|
| 16:17 | 29 | off | Still `in_progress` 840 s after the stop. The "resume" carried the session id in a header and landed in a new session (G47) |
| 16:28 | 29 | off | Resume reached the same session; still `in_progress` 530 s after the stop, when the probe gave up |
| 16:40 | 30 | **on** | **Completed** (`waited 240 s`), 356 s after the start, 274 s after the stop |

Trace of the recovered run (Application Insights, `sentinel-investigator`):

| Time | Span | |
|---|---|---|
| 16:40:41 | `invoke_agent`, 0.8 s | First run; its `wait_seconds` span was never exported, as the process stopped first |
| 16:41:33 | — | Session stopped |
| 16:41:51 | — | Session `last_accessed`: the first poll of the response |
| **16:42:03** | **`invoke_agent`, 241 s, with `execute_tool wait_seconds`, 240 s** | **The recovered run, from the beginning** |
| 16:42:55 | `invoke_agent`, 1.3 s | The probe's explicit resume, not needed |
| 16:46:07 | — | Response `completed` |

The recovered run started 30 s after the stop, before the explicit resume: accessing the session (here, polling the
response) was enough to start it again, and the host's start-up scan re-ran the stored input. It restarted from the
beginning, as Learn describes: the 60 s already waited were done again.

### Benchmark with recovery on

Agent version 31 (recovery on, no test tool), the same 12 runs as round `1428Z` of
[experiment 12](12-long-responses-and-upgrade.md) (agent version 28, recovery off), the same data load, 50k tokens per
minute, background mode.

| Question | Recovery off (`1428Z`) | Recovery on (`1805Z`) | Runs with an empty answer, recovery on |
|---|---|---|---|
| Q1-reference | 1.00 | 1.00 | 0 of 3 |
| Q6-cross-source | 0.83 | 1.00 | 0 of 3 |
| Q9-exfiltration | 0.88 | 0.00 (0.00–0.88) | **2 of 3** (279 s and 4 s) |
| Q10-backup-tampering | 0.75 | 0.00 (0.00–0.75) | **2 of 3** (169 s and 8 s) |

All 12 responses ended `completed`, but 4 had **no answer text**. In each of the 4, the last model call (read back
with `GET …/openai/v1/responses/<id>` from the `gen_ai.response.id` of its `chat` span) had ended **`failed`,
`rate_limit_exceeded`**, and was not retried; the good runs' last call ended `completed`. With recovery on, each model
call runs as a background job of the model service (`POST`, then polling `GET`s, visible in the traces): the token rate
limit then ends the job as `failed` instead of answering HTTP 429, so the 12 SDK retries of
[09](09-concurrent-investigations.md) (G42) never apply, and the host still reports the outer response as completed.
Two runs failed on their first model call (4 and 8 s, no token): the previous run had just used the minute's tokens.

The report's model-call counts are not comparable between the modes: each poll of a model job is recorded as a `chat`
span (56–67 per run, against 13–18 with recovery off). Results: [QUALITY-20261229T1805Z](../../eval/results/QUALITY-20261229T1805Z.md),
[REPORT-20261229T1805Z](../../eval/results/REPORT-20261229T1805Z.md).

After the round, the agent went back to recovery off (version 32, `BACKGROUND_RECOVERY=false`); the switch stays in
the code, off by default.

### Retrying rate-limited model jobs (2026-12-30)

In recovery mode the host submits each model job once, then **polls** it by calling the agent with no input, only the
job's continuation token ([hosting source](https://github.com/microsoft/agent-framework/tree/main/python/packages/foundry_hosting),
`agent-framework-foundry-hosting-responses` 1.0.0rc2, provider-background loop). The chat middleware in
[investigator.py](../../services/agent/investigator.py) `call_model_with_job_retries` now remembers what each job was
submitted with; when a poll finds the job `failed` with `rate_limit_exceeded`, it submits the same input again after
10, 20, 30, 45, then 60 s (12 tries), and returns the new job, which the host then polls.

| Round | Agent | Completed with an answer | Lost | Rate-limited jobs | Recall, median (Q1 / Q6 / Q9 / Q10) |
|---|---|---|---|---|---|
| Recovery off ([1428Z](../../eval/results/QUALITY-20261229T1428Z.md), exp 12) | 28 | 12 of 12 | 0 | — (HTTP 429, retried by the SDK) | 1.00 / 0.83 / 0.88 / 0.75 |
| Recovery on, no retry ([1805Z](../../eval/results/QUALITY-20261229T1805Z.md)) | 31 | 8 of 12 | 4 empty | not retried | 1.00 / 1.00 / 0.00 / 0.00 |
| First retry, resubmitted from the poll (`1942Z`, not graded) | 33 | 6 of 12 | 6 `server_error` | resubmitted with no input → "Inner provider background poll failed (ChatClientInvalidRequestException)" | — |
| Retry with the job's input ([0856Z](../../eval/results/QUALITY-20261230T0856Z.md), [report](../../eval/results/REPORT-20261230T0856Z.md)) | 35 | 10 of 12 | 1 empty (952 s), 1 past the client's 900 s deadline | 17 jobs in 6 runs; 15 succeeded after 1–3 retries, 2 failed all 12 retries (about 10 min) | 1.00 / 0.92 / 0.12 (data too old) / 1.00 |

- The retry mechanism works: no invalid request and no `server_error`; 15 of 17 rate-limited jobs went through.
- In two runs one job stayed rate-limited for about 10 minutes, through 12 retries. Whether failed jobs count against
  the deployment's tokens per minute, so that resubmitting keeps the limit reached, was not checked [inference].
- Q9 asks about "the last day"; its story runs 9 to 8 hours before the scenario (04:20–05:26 UTC on 2026-12-29), so at
  09:00 UTC on 2026-12-30 it was out of range and the agent correctly found nothing (G46). Not a mode effect.
- Agent logs reach the telemetry workspace (`AppTraces`) but not the Application Insights query API used by
  `az monitor app-insights query`, which returned nothing on 2026-12-30: query the workspace with
  `az monitor log-analytics query`.

After this round the agent went back to recovery off (version 36, deployed from `main`).

## Conclusion

- **Recovery works:** with `background_recovery=True`, a background response whose session was stopped mid-run was
  re-run from the beginning 30 s later, when the session was next accessed, and completed. Without it, the response
  stays `in_progress` for good (twice, 530 and 840 s after the stop).
- **But not on this deployment as it is:** recovery requires the inference-service modes, in which a model call that
  hits the token rate limit fails without retry and the response ends `completed` with an empty answer (4 of 12 runs
  at 50k tokens per minute). An empty "completed" answer is worse than a failure for an unattended caller.
- **Default: recovery off** (version 32). Callers that use background mode should treat a response still
  `in_progress` after a deadline as failed and resubmit it; our tools only read, so a resubmission is safe.
- **With the job retry (2026-12-30), 10 of 12 runs completed** instead of 8; two still ended without an answer
  after one job stayed rate-limited for about 10 minutes. At 50k tokens per minute recovery still loses runs that the
  default mode completes (12 of 12), so it stays off. Next to try: the same round at a higher capacity
  (`MODEL_CAPACITY=250`, as in experiment 09). Not shown: recovery during a real investigation (only the wait tool
  was interrupted), recovery after a redeploy rather than a session stop, and what a client streaming the response sees.
