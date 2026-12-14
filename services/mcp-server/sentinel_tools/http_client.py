"""Small JSON-over-HTTPS helpers with the standard library: one place that times calls and counts bytes, which the
benchmark reports per tool call (PRD O3)."""

import json
import time
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass

# Returns a bearer token for a scope, e.g. `lambda scope: credential.get_token(scope).token`.
TokenProvider = Callable[[str], str]

REQUEST_TIMEOUT_SECONDS = 300


@dataclass(frozen=True)
class JsonResponse:
    body: dict
    bytes_returned: int
    latency_ms: float


def post_json(url: str, payload: dict | list, token: str) -> JsonResponse:
    request = urllib.request.Request(url, data=json.dumps(payload).encode(), method="POST")
    return _send(request, token)


def get_json(url: str, token: str) -> JsonResponse:
    return _send(urllib.request.Request(url, method="GET"), token)


def _send(request: urllib.request.Request, token: str) -> JsonResponse:
    request.add_header("Authorization", f"Bearer {token}")
    request.add_header("Content-Type", "application/json")
    started = time.perf_counter()
    with urllib.request.urlopen(request, timeout=REQUEST_TIMEOUT_SECONDS) as response:
        raw_body = response.read()
    latency_ms = (time.perf_counter() - started) * 1000
    # Some APIs answer 204 with no body (e.g. the Logs Ingestion API).
    body = json.loads(raw_body) if raw_body else {}
    return JsonResponse(body=body, bytes_returned=len(raw_body), latency_ms=latency_ms)
