"""The MCP server passes the caller's own tokens through: it reads them from the call's headers, holds none of its own,
and reports a missing token to the model instead of failing the call."""

import json
import unittest
from unittest import mock

from starlette.testclient import TestClient

import mcp_server
from sentinel_agent.table_catalog import ARM_SCOPE, TableInfo

CATALOG = {"SecurityIncident": TableInfo("SecurityIncident", "Analytics", 90, 180, ("TimeGenerated", "Title"))}
ALL_TOKENS = {
    "x-sentinel-arm-token": "caller-arm-token",
    "x-sentinel-loganalytics-token": "caller-loganalytics-token",
    "x-sentinel-graph-token": "caller-graph-token",
}
MCP_HEADERS = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}
WORKSPACE = {"SENTINEL_WORKSPACE_ID": "/subscriptions/x/workspaces/w", "SENTINEL_WORKSPACE_CUSTOMER_ID": "customer"}


def call_list_tables(client: TestClient, token_headers: dict[str, str]) -> dict:
    """Calls the list_tables tool over streamable HTTP, as an MCP client does, and returns the tool's JSON answer."""
    request = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "tools/call",
        "params": {"name": "list_tables", "arguments": {"name_contains": "Incident"}},
    }
    response = client.post("/mcp", json=request, headers=MCP_HEADERS | token_headers)
    response.raise_for_status()
    event_data = next(line[len("data: ") :] for line in response.text.splitlines() if line.startswith("data: "))
    return json.loads(json.loads(event_data)["result"]["content"][0]["text"])


class McpServerTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(mcp_server.http_app(), base_url="http://localhost:8000")
        self.client.__enter__()
        self.addCleanup(self.client.__exit__, None, None, None)
        mcp_server._catalog = None
        self.catalog_tokens: list[str] = []

        def fake_load_catalog(workspace_id, get_token):
            self.catalog_tokens.append(get_token(ARM_SCOPE))
            return CATALOG

        patches = [
            mock.patch.object(mcp_server, "load_catalog", fake_load_catalog),
            mock.patch.dict("os.environ", WORKSPACE),
        ]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)

    def test_the_tool_runs_with_the_token_the_caller_passed(self):
        answer = call_list_tables(self.client, ALL_TOKENS)

        self.assertEqual("SecurityIncident", answer[0]["table"])
        self.assertEqual(["caller-arm-token"], self.catalog_tokens)

    def test_a_missing_token_is_reported_to_the_model(self):
        answer = call_list_tables(self.client, {})

        self.assertIn("x-sentinel-arm-token", answer["error"])
        self.assertEqual([], self.catalog_tokens)


if __name__ == "__main__":
    unittest.main()
