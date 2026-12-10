"""Calls the Sentinel MCP Triage collection with an app-only token (the hunting test app, client credentials) and
prints what each step answers: token claims, initialize, tools/list and a RunAdvancedHuntingQuery call. Answers
QUESTIONS U1: does Triage accept an app-only token? Settings: `azd env get-values > .env`."""

import os

from azure.identity import AzureCliCredential, ClientSecretCredential
from dotenv import load_dotenv

from sentinel_agent.http_client import get_json
from sentinel_agent.triage_probe import INITIALIZE, SENTINEL_MCP_SCOPE, mcp_call, token_claims

PROBE_QUERY = "LakeProbe_CL | take 2"


def test_app_credential() -> ClientSecretCredential:
    """The test app's secret is read from Key Vault as the signed-in user and never printed."""
    secret_url = (
        f"{os.environ['KEY_VAULT_URI'].rstrip('/')}/secrets/{os.environ['HUNTING_TEST_SECRET_NAME']}?api-version=7.4"
    )
    vault_token = AzureCliCredential().get_token("https://vault.azure.net/.default").token
    client_secret = get_json(secret_url, vault_token).body["value"]
    return ClientSecretCredential(os.environ["AZURE_TENANT_ID"], os.environ["HUNTING_TEST_CLIENT_ID"], client_secret)


def main() -> None:
    load_dotenv()
    token = test_app_credential().get_token(SENTINEL_MCP_SCOPE).token
    print(f"token claims: {token_claims(token)}")

    status, body, session_id = mcp_call(token, INITIALIZE)
    print(f"initialize: HTTP {status} {body}")
    if status >= 400:
        return

    mcp_call(token, {"jsonrpc": "2.0", "method": "notifications/initialized"}, session_id)
    status, body, _ = mcp_call(token, {"jsonrpc": "2.0", "id": 2, "method": "tools/list"}, session_id)
    print(f"tools/list: HTTP {status} {body[:300]}")
    query_call = {
        "jsonrpc": "2.0",
        "id": 3,
        "method": "tools/call",
        "params": {"name": "RunAdvancedHuntingQuery", "arguments": {"kqlQuery": PROBE_QUERY}},
    }
    status, body, _ = mcp_call(token, query_call, session_id)
    print(f"RunAdvancedHuntingQuery: HTTP {status} {body}")


if __name__ == "__main__":
    main()
