"""Calls the Sentinel MCP Triage collection with an app-only token (the hunting test app, client credentials) and
prints what each step answers: token claims, initialize, tools/list and a RunAdvancedHuntingQuery call. Answers
QUESTIONS U1: does Triage accept an app-only token? Settings: `azd env get-values > .env`."""

import base64
import json
import os
import urllib.request
from urllib.error import HTTPError

from azure.identity import AzureCliCredential, ClientSecretCredential
from dotenv import load_dotenv

from sentinel_agent.http_client import get_json

TRIAGE_URL = "https://sentinel.microsoft.com/mcp/triage"
# The scope listed in the Triage collection's protected-resource metadata (experiment 00 step 17).
SENTINEL_MCP_SCOPE = "4500ebfb-89b6-4b14-a480-7f749797bfcd/.default"
PROBE_QUERY = "LakeProbe_CL | take 2"


def test_app_credential() -> ClientSecretCredential:
    """The test app's secret is read from Key Vault as the signed-in user and never printed."""
    secret_url = (
        f"{os.environ['KEY_VAULT_URI'].rstrip('/')}/secrets/{os.environ['HUNTING_TEST_SECRET_NAME']}?api-version=7.4"
    )
    vault_token = AzureCliCredential().get_token("https://vault.azure.net/.default").token
    client_secret = get_json(secret_url, vault_token).body["value"]
    return ClientSecretCredential(os.environ["AZURE_TENANT_ID"], os.environ["HUNTING_TEST_CLIENT_ID"], client_secret)


def token_claims(token: str) -> dict:
    payload = token.split(".")[1]
    claims = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
    return {name: claims.get(name) for name in ("aud", "idtyp", "roles", "scp")}


def mcp_call(token: str, message: dict, session_id: str | None) -> tuple[int, str, str | None]:
    request = urllib.request.Request(TRIAGE_URL, data=json.dumps(message).encode(), method="POST")
    request.add_header("Authorization", f"Bearer {token}")
    request.add_header("Content-Type", "application/json")
    request.add_header("Accept", "application/json, text/event-stream")
    if session_id:
        request.add_header("Mcp-Session-Id", session_id)
    try:
        with urllib.request.urlopen(request, timeout=120) as response:
            return response.status, response.read().decode()[:600], response.headers.get("Mcp-Session-Id")
    except HTTPError as error:
        return error.code, error.read().decode()[:600], None


def main() -> None:
    load_dotenv()
    token = test_app_credential().get_token(SENTINEL_MCP_SCOPE).token
    print(f"token claims: {token_claims(token)}")

    initialize = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "initialize",
        "params": {
            "protocolVersion": "2025-06-18",
            "capabilities": {},
            "clientInfo": {"name": "app-only-probe", "version": "0"},
        },
    }
    status, body, session_id = mcp_call(token, initialize, None)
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
