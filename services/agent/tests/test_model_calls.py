"""Model calls go out without streaming even when the hosting server streams the run, so a token rate limit comes back
as an HTTP 429 the SDK retries (experiment 09)."""

import asyncio
import unittest

from agent_framework import ChatContext, ChatResponse, Message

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


if __name__ == "__main__":
    unittest.main()
