"""Starts a background response that waits through the agent's temporary wait_seconds tool, stops the response's
session part-way (azd ai agent sessions stop), and polls the response to see whether it is recovered (experiment 13).
If the response is still unfinished RESUME_AFTER_SECONDS after the stop, a small request is sent to the same session to
start its compute again. Usage: interrupted_response_probe.py <wait seconds> <stop after seconds>.
Settings: FOUNDRY_PROJECT_ENDPOINT; AZD_CONFIG_DIR for the azd call."""

import json
import subprocess
import sys
import time
import urllib.request

from azure.identity import AzureCliCredential

from long_response_probe import AGENT_SCOPE, call, responses_url, summary

POLL_INTERVAL_SECONDS = 15
RESUME_AFTER_SECONDS = 60
GIVE_UP_AFTER_SECONDS = 600


def log(started: float, message: str) -> None:
    print(f"{time.strftime('%H:%M:%S', time.gmtime())} {time.time() - started:6.1f}s {message}", flush=True)


def start_background_wait(seconds: int) -> tuple[dict, str]:
    question = f"Call the tool wait_seconds once with seconds={seconds}, then reply with its output only."
    body = {"input": question, "background": True, "store": True}
    request = urllib.request.Request(responses_url(), data=json.dumps(body).encode(), method="POST")
    request.add_header("Authorization", f"Bearer {AzureCliCredential().get_token(AGENT_SCOPE).token}")
    request.add_header("Content-Type", "application/json")
    with urllib.request.urlopen(request, timeout=120) as response:
        return json.loads(response.read()), response.headers["x-agent-session-id"]


def resume_session(session_id: str) -> str:
    request = urllib.request.Request(
        responses_url(),
        data=json.dumps(
            {"input": "Reply with the word ok, without calling any tool.", "agent_session_id": session_id}
        ).encode(),
    )
    request.add_header("Authorization", f"Bearer {AzureCliCredential().get_token(AGENT_SCOPE).token}")
    request.add_header("Content-Type", "application/json")
    with urllib.request.urlopen(request, timeout=300) as response:
        return f"{response.status} session {response.headers.get('x-agent-session-id', '')[:12]}…"


def main() -> None:
    wait_seconds, stop_after = int(sys.argv[1]), int(sys.argv[2])
    started = time.time()
    answer, session_id = start_background_wait(wait_seconds)
    log(started, f"started {answer['id']} in session {session_id[:12]}… ({answer['status']})")
    time.sleep(stop_after)
    stop = subprocess.run(
        ["azd", "ai", "agent", "sessions", "stop", session_id, "--no-prompt"], capture_output=True, text=True
    )
    stop_time = time.time()
    log(started, f"sessions stop: exit {stop.returncode} {(stop.stdout + stop.stderr).strip()[-200:]}")
    is_resumed = False
    while time.time() - started < GIVE_UP_AFTER_SECONDS:
        time.sleep(POLL_INTERVAL_SECONDS)
        status, body = call("GET", responses_url(f"/{answer['id']}"))
        log(started, f"GET {status} {summary(body)}")
        if body.get("status") not in ("queued", "in_progress"):
            return
        if not is_resumed and time.time() - stop_time > RESUME_AFTER_SECONDS:
            log(started, f"resume: {resume_session(session_id)}")
            is_resumed = True
    log(started, "gave up")


if __name__ == "__main__":
    main()
