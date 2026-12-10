"""Sends rows to a custom table through the Logs Ingestion API (Direct data collection rule), as the signed-in user."""

from datetime import datetime

from azure.identity import AzureCliCredential

from sentinel_agent.http_client import post_json

INGESTION_SCOPE = "https://monitor.azure.com/.default"
INGESTION_API_VERSION = "2023-01-01"


def format_time_generated(moment: datetime) -> str:
    # The lake tier accepts TimeGenerated only in ISO 8601 with microseconds.
    return moment.strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def send_rows(ingestion_endpoint: str, rule_immutable_id: str, stream_name: str, rows: list[dict]) -> None:
    url = (
        f"{ingestion_endpoint.rstrip('/')}/dataCollectionRules/{rule_immutable_id}"
        f"/streams/{stream_name}?api-version={INGESTION_API_VERSION}"
    )
    token = AzureCliCredential().get_token(INGESTION_SCOPE).token
    post_json(url, rows, token)
