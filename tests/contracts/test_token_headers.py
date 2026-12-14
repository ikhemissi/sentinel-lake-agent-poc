"""The agent and the MCP server are deployed separately but agree on one contract: the headers in which the agent passes
its own tokens (ADR-0005). Run with PYTHONPATH=services/agent:services/mcp-server."""

import unittest

import investigator
from sentinel_tools.pass_through import TOKEN_HEADERS as SERVER_TOKEN_HEADERS


class TokenHeaderContractTests(unittest.TestCase):
    def test_the_agent_sends_the_headers_the_server_reads(self):
        self.assertEqual(investigator.TOKEN_HEADERS, SERVER_TOKEN_HEADERS)


if __name__ == "__main__":
    unittest.main()
