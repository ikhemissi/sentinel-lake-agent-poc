"""Polling a background response until the agent's run ends (eval/run_benchmark.py)."""

import unittest

from run_benchmark import run_seconds, wait_for_completion


class WaitForCompletionTests(unittest.TestCase):
    def test_a_background_run_is_polled_until_it_completes(self):
        states = iter([{"id": "r1", "status": "in_progress"}, {"id": "r1", "status": "completed", "output": []}])

        body = wait_for_completion(
            {"id": "r1", "status": "queued"}, fetch=lambda _id: next(states), sleep=lambda _s: None
        )

        self.assertEqual(body["status"], "completed")

    def test_a_run_still_going_at_the_deadline_is_reported_as_a_timeout(self):
        still_running = {"id": "r1", "status": "in_progress"}

        body = wait_for_completion(
            still_running, fetch=lambda _id: still_running, sleep=lambda _s: None, deadline_seconds=10
        )

        self.assertEqual(body["status"], "timeout")


class RunSecondsTests(unittest.TestCase):
    def test_the_service_times_are_preferred_to_the_client_clock(self):
        self.assertEqual(run_seconds({"created_at": 100, "completed_at": 472}, client_seconds=380.2), 372.0)

    def test_the_client_clock_is_used_when_the_service_reports_no_end(self):
        self.assertEqual(run_seconds({"error": "HTTP 424"}, client_seconds=306.1), 306.1)


if __name__ == "__main__":
    unittest.main()
