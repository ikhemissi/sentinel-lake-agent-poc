"""Loads about LAKE_VOLUME_GB of synthetic firewall sessions into the lake-only table LakeVolumeTraffic_CL (experiment 08),
spread over the last 47 hours, so that the GB analyzed by lake queries shows on the billing meter.

Settings: `azd env get-values > .env` (LAKE_VOLUME_*); optional LAKE_VOLUME_GB (default 10), LAKE_VOLUME_WORKERS (16),
LAKE_VOLUME_FIRST_BATCH (default 0: to resume after an interruption with new rows, start above the batches sent).
Prints the JSON bytes sent; the billed size is what the workspace records, read afterwards (experiment 08).
"""

import gzip
import json
import os
import random
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

from azure.identity import AzureCliCredential
from dotenv import load_dotenv

from datagen.logs_ingestion import INGESTION_API_VERSION, INGESTION_SCOPE, format_time_generated

# The Logs Ingestion API accepts 1 MB per call (compressed or not); stay below it.
BATCH_BYTES = 950_000
SPREAD = timedelta(hours=47)
MAX_ATTEMPTS = 8
TOKEN_LIFETIME_SECONDS = 40 * 60
VENDORS = [("Palo Alto Networks", "PAN-OS"), ("Fortinet", "FortiGate"), ("Check Point", "Quantum"), ("Cisco", "ASA")]
DOMAINS = ["cdn.example.net", "updates.example.org", "mail.example.com", "api.example.io", "files.example.net"]


class Token:
    """One token for all workers, renewed before it expires (the Azure CLI is slow to ask for every call)."""

    def __init__(self) -> None:
        self._credential = AzureCliCredential()
        self._lock = threading.Lock()
        self._value = ""
        self._fetched_at = 0.0

    def value(self) -> str:
        with self._lock:
            if time.monotonic() - self._fetched_at > TOKEN_LIFETIME_SECONDS:
                self._value = self._credential.get_token(INGESTION_SCOPE).token
                self._fetched_at = time.monotonic()
            return self._value


def session_row(generator: random.Random, end: datetime) -> dict:
    vendor, product = generator.choice(VENDORS)
    domain = generator.choice(DOMAINS)
    host_number = generator.randint(1, 4000)
    return {
        "TimeGenerated": format_time_generated(end - timedelta(seconds=generator.uniform(0, SPREAD.total_seconds()))),
        "DeviceVendor": vendor,
        "DeviceProduct": product,
        "DeviceAction": "allow" if generator.random() < 0.93 else "deny",
        "SourceIP": f"10.{generator.randint(0, 63)}.{generator.randint(0, 255)}.{generator.randint(1, 254)}",
        "SourceHostName": f"ws-{host_number:04d}",
        "SourcePort": generator.randint(1024, 65535),
        "DestinationIP": f"198.51.100.{generator.randint(1, 254)}",
        "DestinationHostName": domain,
        "DestinationPort": generator.choice([443, 443, 443, 80, 53, 8443]),
        "Protocol": "TCP",
        "RequestURL": f"https://{domain}/{generator.randint(0, 99999):05d}",
        "SentBytes": generator.randint(200, 20_000),
        "ReceivedBytes": generator.randint(500, 2_000_000),
        "Message": f"session {generator.getrandbits(64):016x} policy allow-web rule {generator.randint(1, 400)}",
    }


def batch_body(batch_number: int, end: datetime) -> bytes:
    """About BATCH_BYTES of JSON rows; seeded by the batch number, so a rerun sends the same rows."""
    generator = random.Random(batch_number)
    rows, size = [], 2
    while size < BATCH_BYTES - 1_000:
        row = session_row(generator, end)
        rows.append(row)
        size += len(json.dumps(row)) + 1
    return json.dumps(rows).encode()


def send(url: str, body: bytes, token: Token) -> None:
    for attempt in range(1, MAX_ATTEMPTS + 1):
        # Compressed to save upload bandwidth; the 1 MB limit applies to the uncompressed body too.
        request = urllib.request.Request(url, data=gzip.compress(body), method="POST")
        request.add_header("Authorization", f"Bearer {token.value()}")
        request.add_header("Content-Type", "application/json")
        request.add_header("Content-Encoding", "gzip")
        try:
            with urllib.request.urlopen(request, timeout=120):
                return
        except urllib.error.HTTPError as error:
            is_retryable = error.code == 429 or error.code >= 500
            if not is_retryable or attempt == MAX_ATTEMPTS:
                raise
            time.sleep(float(error.headers.get("Retry-After", 2**attempt)))
        except (urllib.error.URLError, TimeoutError, ConnectionError):
            # A 10 GB upload from one machine meets network timeouts: retry them like throttling.
            if attempt == MAX_ATTEMPTS:
                raise
            time.sleep(2**attempt)


def main() -> None:
    load_dotenv()
    target_bytes = float(os.environ.get("LAKE_VOLUME_GB", "10")) * 1e9
    workers = int(os.environ.get("LAKE_VOLUME_WORKERS", "16"))
    url = (
        f"{os.environ['LAKE_VOLUME_INGESTION_ENDPOINT'].rstrip('/')}/dataCollectionRules/"
        f"{os.environ['LAKE_VOLUME_DCR_IMMUTABLE_ID']}/streams/{os.environ['LAKE_VOLUME_STREAM_NAME']}"
        f"?api-version={INGESTION_API_VERSION}"
    )
    batches = int(target_bytes // BATCH_BYTES) + 1
    first_batch = int(os.environ.get("LAKE_VOLUME_FIRST_BATCH", "0"))
    end = datetime.now(UTC)
    token = Token()
    sent_bytes = 0
    started = time.monotonic()

    def load(batch_number: int) -> int:
        body = batch_body(batch_number, end)
        send(url, body, token)
        return len(body)

    with ThreadPoolExecutor(max_workers=workers) as pool:
        for done, size in enumerate(pool.map(load, range(first_batch, first_batch + batches)), start=1):
            sent_bytes += size
            if done % 500 == 0 or done == batches:
                minutes = (time.monotonic() - started) / 60
                print(f"{done}/{batches} batches, {sent_bytes / 1e9:.2f} GB, {minutes:.1f} min", flush=True)
    print(
        f"Done: {sent_bytes / 1e9:.2f} GB of JSON in {batches} calls, rows from {end - SPREAD:%Y-%m-%d %H:%M} to {end:%H:%M} UTC"
    )


if __name__ == "__main__":
    main()
