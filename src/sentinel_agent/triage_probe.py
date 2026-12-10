"""Probes the Sentinel MCP Triage collection with a given token: token claims (never the token) and the answer to an
MCP `initialize` call. Used to check whether Triage accepts app-only tokens (experiment 01, QUESTIONS U1)."""

import base64
import json
import urllib.request
from urllib.error import HTTPError

TRIAGE_URL = "https://sentinel.microsoft.com/mcp/triage"
# The scope listed in the Triage collection's protected-resource metadata (experiment 00 step 17).
SENTINEL_MCP_SCOPE = "4500ebfb-89b6-4b14-a480-7f749797bfcd/.default"
INITIALIZE = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "initialize",
    "params": {
        "protocolVersion": "2025-06-18",
        "capabilities": {},
        "clientInfo": {"name": "app-only-probe", "version": "0"},
    },
}


def token_claims(token: str) -> dict:
    payload = token.split(".")[1]
    claims = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
    return {name: claims.get(name) for name in ("aud", "idtyp", "roles", "scp")}


def mcp_call(token: str, message: dict, session_id: str | None = None) -> tuple[int, str, str | None]:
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


def probe_initialize(token: str) -> dict:
    status, body, _ = mcp_call(token, INITIALIZE)
    return {"token_claims": token_claims(token), "initialize_status": status, "initialize_body": body}
