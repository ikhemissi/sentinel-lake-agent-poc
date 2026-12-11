"""Calls each tool of the deployed MCP server (infra/mcp-server.tf) as the signed-in user, passing the user's own tokens
in headers as the agent does, and prints each answer's tier, reason and row count. A smoke test before the agent uses it.

Settings: `azd env get-values > .env` (MCP_SERVER_URL, MCP_SERVER_AUDIENCE). Requires an Azure CLI sign-in with the
server's app role (the deployer gets it in infra/mcp-server.tf).
"""

import asyncio
import json
import os

from azure.identity import AzureCliCredential
from dotenv import load_dotenv
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from mcp.shared._httpx_utils import create_mcp_http_client

from sentinel_agent.pass_through import TOKEN_HEADERS

TOOL_CALLS = [
    ("list_tables", {"name_contains": "Scenario"}),
    ("run_query", {"table": "SecurityIncident", "kql": "SecurityIncident | take 3", "lookback_hours": 168}),
    ("expand_to_lake", {"entity_type": "host", "value": "XYZ001", "lookback_hours": 168, "reason": "smoke test"}),
]


def request_headers(credential: AzureCliCredential) -> dict[str, str]:
    server_token = credential.get_token(f"{os.environ['MCP_SERVER_AUDIENCE']}/.default").token
    headers = {"Authorization": f"Bearer {server_token}"}
    for scope, header in TOKEN_HEADERS.items():
        headers[header] = credential.get_token(scope).token
    return headers


def summary(answer: object) -> str:
    if isinstance(answer, list):
        return f"{len(answer)} tables, e.g. {answer[:2]}"
    if "error" in answer:
        return f"error: {answer['error']}"
    if "hits" in answer:
        return f"hits per lake-only table: {answer['hits']}"
    return f"tier={answer.get('tier')} reason={answer.get('route_reason')} rows={answer.get('row_count')}"


async def main() -> None:
    load_dotenv()
    headers = request_headers(AzureCliCredential())
    async with (
        create_mcp_http_client(headers=headers) as http_client,
        streamable_http_client(os.environ["MCP_SERVER_URL"], http_client=http_client) as (read, write),
        ClientSession(read, write) as session,
    ):
        await session.initialize()
        tools = await session.list_tools()
        print("tools:", [tool.name for tool in tools.tools])
        for name, arguments in TOOL_CALLS:
            result = await session.call_tool(name, arguments)
            print(f"{name}: {summary(json.loads(result.content[0].text))}")


if __name__ == "__main__":
    asyncio.run(main())
