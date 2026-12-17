"""Sends several benchmark questions to the deployed agent at the same moment, to see how it behaves when investigations
share one model deployment (Q2.4). Writes the same files as eval/run_benchmark.py (runs-<stamp>.csv, answers-<stamp>.jsonl),
so eval/build_report.py and eval/grade_answers.py read them unchanged.
Settings: `azd env get-values > .env`; QUESTION_IDS (comma-separated, repeat an id to send it several times);
PARALLEL=1 sends them one after the other instead, as the baseline.
"""

import csv
import json
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime

from azure.identity import AzureCliCredential
from dotenv import load_dotenv

from run_benchmark import CSV_COLUMNS, EVAL_DIR, answer_text, ask, run_row


def selected_questions() -> list[dict]:
    """The questions to send, in QUESTION_IDS order, repeats included."""
    questions_by_id = {question["id"]: question for question in json.loads((EVAL_DIR / "questions.json").read_text())}
    return [questions_by_id[question_id] for question_id in os.environ["QUESTION_IDS"].split(",")]


def investigate(question: dict, run: int, credential: AzureCliCredential) -> tuple[dict, str]:
    started = datetime.now(UTC)
    trace_id, body, seconds, status = ask(question["text"], credential)
    row = run_row(question["id"], run, trace_id, started, status, seconds, body)
    print(f"{question['id']} run {run}: {status} in {seconds:.0f} s (trace {trace_id})", flush=True)
    return row, answer_text(body) or body.get("error", "")


def main() -> None:
    load_dotenv()
    questions = selected_questions()
    parallel = int(os.environ.get("PARALLEL", str(len(questions))))
    stamp = f"{datetime.now(UTC):%Y%m%dT%H%MZ}"
    credential = AzureCliCredential()
    # Fetch the token once before the threads start, so they share the cached one.
    credential.get_token("https://ai.azure.com/.default")

    with ThreadPoolExecutor(max_workers=parallel) as pool:
        futures = [pool.submit(investigate, question, run, credential) for run, question in enumerate(questions, 1)]
        results = [future.result() for future in futures]

    results_dir = EVAL_DIR / "results"
    with (
        (results_dir / f"runs-{stamp}.csv").open("w", newline="") as runs_file,
        (results_dir / f"answers-{stamp}.jsonl").open("w") as answers_file,
    ):
        writer = csv.DictWriter(runs_file, fieldnames=CSV_COLUMNS)
        writer.writeheader()
        for row, answer in results:
            writer.writerow(row)
            answers_file.write(json.dumps({**row, "answer": answer}) + "\n")
    print(f"Done: eval/results/runs-{stamp}.csv (parallel {parallel})")


if __name__ == "__main__":
    main()
