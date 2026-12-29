"""Asks the deployed agent to wait a given time through its temporary wait_seconds tool, in the foreground or as a stored
background response, and reports how the run ends (experiment 12, GOTCHAS G43: runs past about 300 s failed).
Usage: long_response_probe.py <seconds> <foreground|background>. Settings: FOUNDRY_PROJECT_ENDPOINT from the azd env."""

import json
import os
import sys
import time
import urllib.request
from urllib.error import HTTPError

from azure.identity import AzureCliCredential

AGENT_SCOPE = "https://ai.azure.com/.default"
CLIENT_TIMEOUT_SECONDS = 900
POLL_INTERVAL_SECONDS = 15


def responses_url(suffix: str = "") -> str:
    project = os.environ["FOUNDRY_PROJECT_ENDPOINT"].rstrip("/")
    return f"{project}/agents/sentinel-investigator/endpoint/protocols/openai/responses{suffix}?api-version=v1"


def call(method: str, url: str, body: dict | None = None) -> tuple[int, dict]:
    token = AzureCliCredential().get_token(AGENT_SCOPE).token
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(url, data=data, method=method)
    request.add_header("Authorization", f"Bearer {token}")
    request.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(request, timeout=CLIENT_TIMEOUT_SECONDS) as response:
            return response.status, json.loads(response.read() or b"{}")
    except HTTPError as error:
        text = error.read().decode()[:600]
        return error.code, {"error_text": text}


def summary(body: dict) -> dict:
    texts = [
        c.get("text", "")
        for item in body.get("output", [])
        for c in (item.get("content") or [])
        if c.get("type") == "output_text"
    ]
    return {
        "id": body.get("id"),
        "status": body.get("status"),
        "error": body.get("error") or body.get("error_text"),
        "answer": " ".join(texts)[:200],
    }


def main() -> None:
    seconds, mode = int(sys.argv[1]), sys.argv[2]
    question = f"Call the tool wait_seconds once with seconds={seconds}, then reply with its output only."
    body = {"input": question}
    if mode == "background":
        body |= {"background": True, "store": True}
    started = time.time()
    print(time.strftime("%H:%M:%S", time.gmtime()), "start", mode, seconds)
    status, answer = call("POST", responses_url(), body)
    print(f"{time.time() - started:6.1f}s POST {status} {summary(answer)}", flush=True)
    while mode == "background" and status < 400 and answer.get("status") in ("queued", "in_progress"):
        time.sleep(POLL_INTERVAL_SECONDS)
        status, answer = call("GET", responses_url(f"/{answer['id']}"))
        print(f"{time.time() - started:6.1f}s GET {status} {summary(answer)}", flush=True)
    print(time.strftime("%H:%M:%S", time.gmtime()), "end")


if __name__ == "__main__":
    main()
