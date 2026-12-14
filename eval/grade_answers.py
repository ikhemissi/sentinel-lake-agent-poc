"""Grades the recorded answers of a benchmark (eval/run_benchmark.py) against the expected facts per question
(eval/expected_facts.json), by code: per run, facts found and missed, must-not hits and recall; per question, median
recall (min–max), the facts missed most and the must-not hits. Writes eval/results/quality-<stamp>.csv and
eval/results/QUALITY-<stamp>.md. No Azure, network or model call.
Usage: PYTHONPATH=services/mcp-server:eval uv run python eval/grade_answers.py <stamp>
"""

import csv
import json
import sys
from collections import Counter
from pathlib import Path

from benchmark.costs import spread
from benchmark.quality import QuestionFacts, grade_answer, load_expected_facts

EVAL_DIR = Path(__file__).resolve().parent
RESULTS_DIR = EVAL_DIR / "results"
RECALL_NOTE = (
    "Recall: facts found / expected facts, per run, graded by code against "
    "[expected_facts.json](../expected_facts.json) (facts from the test data generators). Median (min–max) per "
    "question over completed runs; missed facts and must-not hits with the number of runs they occur in."
)
QUALITY_COLUMNS = ["question_id", "run", "status", "recall", "facts_found", "facts_missed", "must_not_hits"]


def graded_runs(stamp: str, expected: dict[str, QuestionFacts]) -> list[dict]:
    with (RESULTS_DIR / f"answers-{stamp}.jsonl").open() as answers_file:
        answers = [json.loads(line) for line in answers_file if line.strip()]
    rows = []
    for answer in answers:
        # A failed run records its error object ({"code", "message"}) as the answer: there is no text to grade.
        answer_text = answer["answer"] if isinstance(answer.get("answer"), str) else ""
        grade = grade_answer(answer_text, expected[answer["question_id"]])
        rows.append(
            {
                "question_id": answer["question_id"],
                "run": answer["run"],
                "status": answer.get("status", "completed"),
                "recall": f"{grade.recall:.2f}",
                "facts_found": " ".join(grade.found),
                "facts_missed": " ".join(grade.missed),
                "must_not_hits": " ".join(grade.must_not_hits),
            }
        )
    return rows


def counted(fact_ids: list[str], runs: int) -> str:
    """Most frequent first; ties in the order first met (runs in file order, facts in expected_facts.json order)."""
    if not fact_ids:
        return "none"
    return ", ".join(f"{fact_id} ({count} of {runs})" for fact_id, count in Counter(fact_ids).most_common())


def summary_table(rows: list[dict], questions: list[dict]) -> list[str]:
    lines = ["| Question | Kind | Runs | Recall, median (min–max) | Facts missed | Must-not hits |", "|---" * 6 + "|"]
    for question in questions:
        runs = [row for row in rows if row["question_id"] == question["id"] and row["status"] == "completed"]
        if not runs:
            continue
        low, middle, high = spread([float(run["recall"]) for run in runs])
        missed = [fact_id for run in runs for fact_id in run["facts_missed"].split()]
        must_not_hits = [fact_id for run in runs for fact_id in run["must_not_hits"].split()]
        recall = f"{middle:.2f} ({low:.2f}–{high:.2f})"
        lines.append(
            f"| {question['id']} | {question['kind']} | {len(runs)} | {recall} | "
            f"{counted(missed, len(runs))} | {counted(must_not_hits, len(runs))} |"
        )
    return lines


def write_report(stamp: str, rows: list[dict], questions: list[dict]) -> None:
    failed = [row for row in rows if row["status"] != "completed"]
    lines = [
        f"# Answer quality {stamp}",
        "",
        RECALL_NOTE,
        "",
        *summary_table(rows, questions),
        "",
        f"Failed runs (not graded above): {len(failed)}"
        + (" (" + ", ".join(f"{row['question_id']} run {row['run']}" for row in failed) + ")" if failed else ""),
        "",
        f"Per-run grades: [quality-{stamp}.csv](quality-{stamp}.csv); answers: [answers-{stamp}.jsonl](answers-{stamp}.jsonl).",
    ]
    (RESULTS_DIR / f"QUALITY-{stamp}.md").write_text("\n".join(lines) + "\n")


def main() -> None:
    stamp = sys.argv[1]
    expected = load_expected_facts(EVAL_DIR / "expected_facts.json")
    questions = json.loads((EVAL_DIR / "questions.json").read_text())
    rows = graded_runs(stamp, expected)
    with (RESULTS_DIR / f"quality-{stamp}.csv").open("w", newline="") as quality_file:
        writer = csv.DictWriter(quality_file, fieldnames=QUALITY_COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
    write_report(stamp, rows, questions)
    print(f"Report: eval/results/QUALITY-{stamp}.md ({len(rows)} runs graded)")


if __name__ == "__main__":
    main()
