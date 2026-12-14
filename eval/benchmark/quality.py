"""Grades an answer against the expected facts of its question (eval/expected_facts.json): which facts it states, which
it misses, which must-not claims it makes, and its recall (facts found / expected facts)."""

import json
import re
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Fact:
    fact_id: str
    description: str
    forms: list[str]


@dataclass(frozen=True)
class QuestionFacts:
    facts: list[Fact]
    must_not: list[Fact]


@dataclass(frozen=True)
class Grade:
    found: list[str]
    missed: list[str]
    must_not_hits: list[str]
    recall: float


def load_expected_facts(path: Path) -> dict[str, QuestionFacts]:
    questions = json.loads(path.read_text())["questions"]
    return {
        question_id: QuestionFacts(
            facts=[to_fact(entry) for entry in entries["facts"]],
            must_not=[to_fact(entry) for entry in entries["must_not"]],
        )
        for question_id, entries in questions.items()
    }


def to_fact(entry: dict) -> Fact:
    return Fact(fact_id=entry["id"], description=entry["description"], forms=entry["forms"])


def plain_text(answer: str) -> str:
    """Markdown emphasis and code marks split phrases ("resolved `updates.example.invalid`"), and line breaks fall
    anywhere: remove the marks and collapse whitespace so that a form matches however the answer was laid out."""
    without_marks = answer.replace("**", "").replace("`", "")
    return " ".join(without_marks.split())


def states(text: str, fact: Fact) -> bool:
    return any(re.search(form, text, re.IGNORECASE) for form in fact.forms)


def grade_answer(answer: str, question_facts: QuestionFacts) -> Grade:
    text = plain_text(answer)
    found = [fact.fact_id for fact in question_facts.facts if states(text, fact)]
    missed = [fact.fact_id for fact in question_facts.facts if fact.fact_id not in found]
    must_not_hits = [fact.fact_id for fact in question_facts.must_not if states(text, fact)]
    expected_count = len(question_facts.facts)
    recall = len(found) / expected_count if expected_count else 0.0
    return Grade(found=found, missed=missed, must_not_hits=must_not_hits, recall=recall)
