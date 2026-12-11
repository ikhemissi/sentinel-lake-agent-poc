"""Grading answers against expected facts: forms in other formats, missed facts, must-not claims, recall per run, and
the expected facts file itself."""

import json
import unittest
from pathlib import Path

from benchmark.quality import Fact, QuestionFacts, grade_answer, load_expected_facts

ROOT = Path(__file__).resolve().parents[1]
EVAL_DIR = ROOT / "eval"
BYTES_RECEIVED = Fact("bytes-received", "1,843,200 bytes received", ["1[,. ]?843[,. ]?200", "1\\.8\\d*\\s?MB"])
CHECK_IN = Fact("check-in", "Check-ins to /check", ["/check\\b"])
DNS_RESOLUTION = Fact("dns-resolution", "Resolved to 203.0.113.77", ["resolv\\w* .{0,80}203\\.0\\.113\\.77"])
INVENTED_DOWNLOAD = Fact("invented-download-command", "A download command", ["Invoke-WebRequest"])
DESTINATION = QuestionFacts(facts=[BYTES_RECEIVED, CHECK_IN, DNS_RESOLUTION], must_not=[INVENTED_DOWNLOAD])


class FactFormTests(unittest.TestCase):
    def test_a_byte_count_written_with_separators_counts(self):
        grade = grade_answer("It received **1,843,200 bytes**.", DESTINATION)

        self.assertIn("bytes-received", grade.found)

    def test_a_byte_count_written_in_megabytes_counts(self):
        grade = grade_answer("About 1.8 MB came back from the host.", DESTINATION)

        self.assertIn("bytes-received", grade.found)

    def test_a_phrase_split_by_markdown_marks_and_line_breaks_counts(self):
        grade = grade_answer("The host resolved `updates.example.invalid`\nto **203.0.113.77**.", DESTINATION)

        self.assertIn("dns-resolution", grade.found)

    def test_forms_ignore_case(self):
        grade = grade_answer("A later request to /CHECK followed.", DESTINATION)

        self.assertIn("check-in", grade.found)


class GradeTests(unittest.TestCase):
    def test_a_fact_the_answer_does_not_state_is_missed(self):
        grade = grade_answer("It received 1,843,200 bytes.", DESTINATION)

        self.assertEqual(grade.missed, ["check-in", "dns-resolution"])

    def test_a_must_not_claim_is_reported(self):
        grade = grade_answer("The script ran Invoke-WebRequest to fetch agent.bin.", DESTINATION)

        self.assertEqual(grade.must_not_hits, ["invented-download-command"])

    def test_an_answer_without_must_not_claims_has_no_hits(self):
        grade = grade_answer("It received 1,843,200 bytes.", DESTINATION)

        self.assertEqual(grade.must_not_hits, [])

    def test_recall_is_facts_found_over_expected_facts(self):
        grade = grade_answer("It received 1,843,200 bytes, then checked in to /check.", DESTINATION)

        self.assertAlmostEqual(grade.recall, 2 / 3)

    def test_an_empty_answer_has_zero_recall(self):
        self.assertEqual(grade_answer("", DESTINATION).recall, 0.0)


class ExpectedFactsFileTests(unittest.TestCase):
    def setUp(self):
        self.entries = json.loads((EVAL_DIR / "expected_facts.json").read_text())["questions"]

    def test_every_benchmark_question_has_facts(self):
        question_ids = [question["id"] for question in json.loads((EVAL_DIR / "questions.json").read_text())]

        self.assertEqual(sorted(self.entries), sorted(question_ids))
        for question_id in question_ids:
            self.assertTrue(self.entries[question_id]["facts"], question_id)

    def test_every_fact_comes_from_a_tier(self):
        for question_id, entries in self.entries.items():
            for fact in entries["facts"]:
                self.assertIn(fact["tier"], ["analytics", "lake"], f"{question_id} {fact['id']}")

    def test_every_fact_names_an_existing_generator_line(self):
        for question_id, entries in self.entries.items():
            for fact in entries["facts"] + entries["must_not"]:
                path, line = fact["source"].rsplit(":", 1)
                line_count = len((ROOT / path).read_text().splitlines())

                self.assertLessEqual(int(line), line_count, f"{question_id} {fact['id']}")


class BaselineTests(unittest.TestCase):
    """The known gap of experiment 04: Q5 often misses the Windows logon (event 4624 in WindowsSecurityEvents_CL)."""

    def setUp(self):
        expected = load_expected_facts(EVAL_DIR / "expected_facts.json")
        answers_file = EVAL_DIR / "results" / "answers-20261211T1835Z.jsonl"
        answers = [json.loads(line) for line in answers_file.read_text().splitlines()]
        self.q5_grades = {
            answer["run"]: grade_answer(answer["answer"], expected["Q5-user-activity"])
            for answer in answers
            if answer["question_id"] == "Q5-user-activity"
        }

    def test_run_1_names_the_windows_logon(self):
        self.assertIn("windows-logon", self.q5_grades[1].found)

    def test_run_2_misses_the_windows_logon(self):
        self.assertIn("windows-logon", self.q5_grades[2].missed)

    def test_run_3_mentions_windows_without_the_logon_and_denies_it(self):
        self.assertIn("windows-logon", self.q5_grades[3].missed)
        self.assertIn("denies-windows-logon", self.q5_grades[3].must_not_hits)


if __name__ == "__main__":
    unittest.main()
