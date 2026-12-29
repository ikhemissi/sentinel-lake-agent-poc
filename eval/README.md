# Eval: benchmark, cost report and answer grading

Measures the deployed agent: how long an investigation takes, what it costs, and how many expected facts it finds.

| Script | What it does |
|---|---|
| [run_benchmark.py](run_benchmark.py) | Runs the 10 questions of [questions.json](questions.json) `RUNS_PER_QUESTION` times (default 3) against the agent's endpoint, each with its own trace id, as a stored background response polled until it ends (`RESPONSE_MODE=foreground` for one request, which ends at about 300 s, G43); writes `results/runs-<stamp>.csv` and `answers-<stamp>.jsonl` |
| [build_report.py](build_report.py) | Reads each run's telemetry (model calls, tokens, queries per tier) and prices it at public list prices ([pricing.json](pricing.json)); writes `results/REPORT-<stamp>.md` |
| [run_concurrency.py](run_concurrency.py) | Sends the questions of `QUESTION_IDS` (repeats allowed) at the same moment, or one after the other with `PARALLEL=1`; same result files as `run_benchmark.py` |
| [grade_answers.py](grade_answers.py) | Grades the answers by code against [expected_facts.json](expected_facts.json) (facts and must-nots per question, each citing the test-data line it comes from); writes `results/QUALITY-<stamp>.md` |
| [compare_entity_detection.py](compare_entity_detection.py) | Compares schema-based entity-column detection with the former fixed list (ADR-0006 test T3) |

`benchmark/` holds the helpers: costs, telemetry queries, grading.

## Why it is built this way

- **Costs from telemetry, not from the endpoint's `usage`:** the endpoint reported 3 times the input tokens (G29).
- **Public list prices:** customers' discounts differ; read from the Azure Retail Prices API.
- **Grading by code against facts from the generators:** repeatable and free; no model judges a model. The facts were
  written for this scenario, so scores are an upper bound.
- **"Nothing found" questions (Q7, Q8):** they ask about a host and an IP that no generator produces; the right answer
  says nothing was found, and inventing a time, a byte count or an allowed connection for them is a must-not hit.
- **Unseen incident types (Q9, Q10):** a data exfiltration and a backup tampering, which the agent's playbooks
  (`services/agent/skills/`) weren't written for: they show how far the scores of Q1-Q6 depend on a playbook.
- **Compare runs on the same data:** reload the test data before a benchmark, and compare benchmarks run on the same
  load (G38).

## Run

```bash
PYTHONPATH=services/mcp-server:eval uv run python eval/run_benchmark.py
# ~5 minutes later, for telemetry:
PYTHONPATH=services/mcp-server:eval uv run python eval/build_report.py <stamp>
PYTHONPATH=services/mcp-server:eval uv run python eval/grade_answers.py <stamp>
```

Results of every run so far are in [results/](results), with the experiment that used them.
