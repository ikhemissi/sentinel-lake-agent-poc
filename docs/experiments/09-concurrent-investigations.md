# 09 — Five investigations at once on one 50k tokens-per-minute deployment

**Date:** 2026-12-17, round 4 on 2026-12-18 · **Answers:** Q2.4 · **Versions:** agent versions 15 (as in experiment 07) to 21, Microsoft Agent
Framework 1.27.0 with `agent-framework-foundry-hosting` 1.0.0b261208, OpenAI Python SDK 3.66.0, gpt-6-luna
`2026-09-22` (Data Zone Standard, capacity 50: 50,000 tokens and 50 requests per minute), MCP server at `114678c`

## Goal

See what happens when five investigations share the agent and its model deployment at the same moment: do they all
complete, how much slower are they, and does answer quality hold? Confirmed if 5 of 5 complete with the recall of the
sequential runs; refuted by failed runs or lower recall.

## Setup

- Fresh test data (G38): scenario `XYZ001-3d98e5e8` loaded at 14:44 UTC (`load_scenario.py`), its lake data at 15:40
  (`load_network_sessions.py`, `load_security_sources.py`); rounds from 16:00 UTC, over 20 minutes later.
- [eval/run_concurrency.py](../../eval/run_concurrency.py) sends the questions of `QUESTION_IDS` at the same moment
  (`PARALLEL=1`: one after the other), one thread each, and writes the same result files as the benchmark, so
  `eval/grade_answers.py` grades them unchanged.
- Five questions of different weight: Q1 (reference), Q3 (Analytics), Q4 (lake), Q5 (lake expansion), Q6 (cross-source,
  the heaviest); then Q6 five times.
- Deployment limits read from `Microsoft.CognitiveServices/accounts/deployments` (`rateLimits`): 50 requests and 50,000
  tokens per 60 s. Quota for this model and SKU in the region: 333 (thousand tokens per minute), 50 used.

## Steps

1. Round 1: the five questions one after the other (`PARALLEL=1`).
2. Round 2: the same five at once, twice (16:11 and 16:28 UTC).
3. Diagnosis: the failures were HTTP 500 `server_error` for the caller and `ChatClientException` in the agent's log,
   with no message. Agent version 16 with `TELEMETRY_SENSITIVE_DATA=true` (diagnosis only; back to `false` in version
   17) logged the cause. A probe from the laptop then sent 12 calls in parallel, half of them streamed.
4. Fix in the agent ([investigator.py](../../services/agent/investigator.py)): a chat middleware
   `call_model_without_streaming` (version 18), then 12 SDK retries instead of 6 (version 19). Round 2b and 2c.
5. Round 3: Q6 five times at once (version 19), then again with the tool loop limited to 210 s instead of 300 s
   (version 20, round 3b). Version 21 restores 300 s.
6. Grading: `eval/grade_answers.py <stamp>` for every round.

## Result

| Round | Agent | Completed | Seconds per run | Recall of completed runs | Results |
|---|---|---|---|---|---|
| 1. One after the other | 15 | 5/5 | 78, 78, 91, 150, 160 (557 in total) | 1.00, Q5 0.67 | `20261217T1600Z` |
| 2. Five at once | 15 | 2/5 | 47–74 (failed), 86, 163 | 1.00 | `20261217T1611Z` |
| 2, again | 16 (diagnosis) | 2/5 | 62–67 (failed), 78, 204 | 1.00 | `20261217T1628Z` |
| 2b. Five at once | 18: no streaming, 6 retries | 4/5 | 86–268; Q1 failed at 120 | 1.00 | `20261217T1740Z` |
| 2c. Five at once | 19: no streaming, 12 retries | **5/5** | 73, 87, 95, 204, 219 | 1.00, Q3 0.00 | `20261217T1951Z` |
| 3. Q6 five times | 19 | 1/5 | 278; 4 failed at 303–305 | 1.00 | `20261217T1956Z` |
| 3b. Q6 five times | 20: tool loop 210 s | 1/5 | 252; 4 failed at 305 | 0.50 | `20261217T2009Z` |
| 4. Q6 five times, 2026-12-18 | 21, deployment at **250k** tokens per minute | **5/5** | 224, 234, 245, 259, 275 | 1.00 (0.92–1.00) | `20261218T2225Z` |

**Rate limit inside the stream.** With sensitive data logged, the cause of round 2's failures was
`openai.APIError: Model deployment rate limit exceeded … exceeded token rate limit`, raised while reading a streamed
response. The hosting package always runs the agent streamed, so every model call was streamed. The laptop probe
showed both forms of the same limit:

| Call | How the limit came back | Retried by the SDK |
|---|---|---|
| Not streamed | HTTP 429, `retry-after: 5` | yes |
| Streamed | HTTP 200, then an error event in the stream | no |

The deployment's `AzureOpenAIRequests` metric counted only status 200 for round 2, and its `ClientErrors` were project
API calls: neither metric showed the limit. With the middleware, the agent's log showed `HTTP/1.1 429 Too Many
Requests` and `Retrying request in 3–10 seconds (retry n of 6)`; one run used its 6 retries in 48 s, less than the
limit's 60 s window, hence 12.

**About 300 s per request.** In rounds 3 and 3b, the runs still going after about 300 s all ended together: the agent
logged "Failed to persist the Agent Framework session after a successful request", its `POST
…/storage/responses/<id>` to Foundry storage answered 401, and the caller got HTTP 424 (one 500). No run of any
benchmark lasted more than 300 s and completed. In round 3b one failed run's timeline: tools until 131 s, then the final
model call from 167 s, waiting on 8 rate-limit retries (5–42 s each) until the request ended at 307 s. The tool-loop
limit is checked between steps, so it doesn't shorten a model call waiting on retries; the one completed run of round
3b answered with recall 0.50.

**Quality.** Completed runs kept their recall, with two exceptions not caused by concurrency: Q5 in round 1 missed the
Windows logon (0.67, as before the skills, experiment 07), and Q3 in round 2c queried other process tables, not the
scenario's, and reported finding nothing (0.00; 1.00 in the three other rounds).

**More capacity (round 4, 2026-12-18 22:25 UTC).** The deployment's capacity was raised from 50 to 250 (`MODEL_CAPACITY`,
`azd provision`, preview: one in-place change; 250 of the 333 quota) and set back to 50 afterwards. Five Q6 runs at once
all completed, with 20 rate-limit retries in total and prompt tokens peaking at 231k in one minute: the heaviest
question still runs close to both the new limit and the ~300 s ceiling. Data Zone Standard bills per token, so the
higher capacity cost nothing while idle.

## Conclusion

- **Q2.4:** five investigations at once on 50k tokens per minute complete only once rate limits are retried, and
  only while each fits in about 300 s. Light and mixed questions did (5/5 in round 2c, the longest 219 s against 160 s
  alone); five of the heaviest didn't (1/5). Retrying turns failures into waiting; it doesn't add capacity.
- **Agent change kept:** model calls without streaming, 12 retries (GOTCHAS G42). Callers that need several heavy
  investigations at once need a larger deployment (the quota allows 333k here), a queue in front of the agent, or
  background responses, none tested here.
- **With 250k tokens per minute, five heavy investigations at once completed (5/5, 224–275 s)**: sizing the deployment
  for the concurrency is enough here, but with little margin (231k peak, runs within 25 s of the ceiling).
- Not shown: the cause of the 401 after about 300 s (an inference: a per-request credential or time limit, not found
  in the documentation, G43); whether background mode avoids it; behaviour with more capacity.
