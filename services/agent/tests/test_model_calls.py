"""Model calls go out without streaming even when the hosting server streams the run, so a token rate limit comes back
as an HTTP 429 the SDK retries (experiment 09)."""

import asyncio
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from agent_framework import ChatContext, ChatResponse, Message

import investigator
from investigator import call_model_without_streaming


def streamed_context() -> ChatContext:
    return ChatContext(
        client=None, messages=[Message("user", ["Which team owns fin-ws-042?"])], options={}, stream=True
    )


async def run_middleware(context: ChatContext) -> tuple[list[bool], list[str], ChatResponse]:
    streamed_calls = []
    model_reply = ChatResponse(messages=[Message("assistant", ["Finance owns fin-ws-042."])])

    async def call_model() -> None:
        streamed_calls.append(context.stream)
        context.result = model_reply

    await call_model_without_streaming(context, call_model)
    texts = [update.text async for update in context.result]
    return streamed_calls, texts, await context.result.get_final_response()


class ModelCallWithoutStreamingTests(unittest.TestCase):
    def test_a_streamed_run_calls_the_model_without_streaming_and_replays_its_reply(self):
        context = streamed_context()

        streamed_calls, texts, final_response = asyncio.run(run_middleware(context))

        self.assertEqual(streamed_calls, [False])
        self.assertEqual("".join(texts), "Finance owns fin-ws-042.")
        self.assertEqual(final_response.text, "Finance owns fin-ws-042.")
        self.assertTrue(context.stream)


def model_job(job_id: str, status: str, error_code: str | None = None, text: str = "") -> ChatResponse:
    """A model reply in the background-job mode: the job's id and status sit on the raw response, and a running job
    carries a continuation token the host polls with."""
    raw = SimpleNamespace(id=job_id, status=status, error=SimpleNamespace(code=error_code) if error_code else None)
    token = {"response_id": job_id} if status in ("queued", "in_progress") else None
    return ChatResponse(
        messages=[Message("assistant", [text] if text else [])], raw_representation=raw, continuation_token=token
    )


async def call_middleware(context: ChatContext, replies: list[ChatResponse], calls_seen: list[ChatContext]) -> None:
    async def call_model() -> None:
        calls_seen.append(ChatContext(client=None, messages=list(context.messages), options=dict(context.options)))
        context.result = replies.pop(0)

    with patch.object(investigator, "RATE_LIMITED_JOB_RETRY_DELAYS_SECONDS", (0, 0, 0)):
        await call_model_without_streaming(context, call_model)


def submit(question: str) -> ChatContext:
    return ChatContext(client=None, messages=[Message("user", [question])], options={"background": True})


def poll(job_id: str) -> ChatContext:
    return ChatContext(
        client=None, messages=[], options={"background": True, "continuation_token": {"response_id": job_id}}
    )


class RateLimitedModelJobTests(unittest.TestCase):
    """With BACKGROUND_RECOVERY the host submits a model job, then polls it with no input; a rate-limited job ends
    "failed" instead of HTTP 429 (G49)."""

    def setUp(self):
        investigator.submitted_model_jobs.clear()

    def test_a_job_found_rate_limited_by_a_poll_is_submitted_again_with_its_original_input(self):
        calls_seen = []
        asyncio.run(call_middleware(submit("Investigate XYZ001"), [model_job("job-1", "in_progress")], calls_seen))
        polling = poll("job-1")

        asyncio.run(
            call_middleware(
                polling,
                [model_job("job-1", "failed", "rate_limit_exceeded"), model_job("job-2", "in_progress")],
                calls_seen,
            )
        )

        resubmission = calls_seen[2]
        self.assertEqual(resubmission.messages[0].text, "Investigate XYZ001")
        self.assertNotIn("continuation_token", resubmission.options)
        self.assertEqual(polling.result.continuation_token, {"response_id": "job-2"})

    def test_a_completed_job_is_not_submitted_again(self):
        calls_seen = []
        asyncio.run(call_middleware(submit("Investigate XYZ001"), [model_job("job-1", "in_progress")], calls_seen))

        asyncio.run(call_middleware(poll("job-1"), [model_job("job-1", "completed", text="Done.")], calls_seen))

        self.assertEqual(len(calls_seen), 2)
        self.assertEqual(investigator.submitted_model_jobs, {})

    def test_a_job_that_failed_for_another_reason_is_not_submitted_again(self):
        calls_seen = []
        asyncio.run(call_middleware(submit("Investigate XYZ001"), [model_job("job-1", "in_progress")], calls_seen))

        asyncio.run(call_middleware(poll("job-1"), [model_job("job-1", "failed", "server_error")], calls_seen))

        self.assertEqual(len(calls_seen), 2)


if __name__ == "__main__":
    unittest.main()
