"""The identity scripts query Sentinel with: the signed-in user (Azure CLI), or with QUERY_IDENTITY=hunting-test the test
app of infra/hunting-test-app.tf, which holds the agent's permissions (app-only, Graph ThreatHunting.Read.All)."""

import os

from azure.identity import AzureCliCredential, ClientSecretCredential

from sentinel_agent.http_client import get_json


def make_credential():
    cli_credential = AzureCliCredential()
    if os.environ.get("QUERY_IDENTITY") != "hunting-test":
        return cli_credential
    # The test app's secret is read from Key Vault as the signed-in user and never printed.
    secret_url = (
        f"{os.environ['KEY_VAULT_URI'].rstrip('/')}/secrets/{os.environ['HUNTING_TEST_SECRET_NAME']}?api-version=7.4"
    )
    vault_token = cli_credential.get_token("https://vault.azure.net/.default").token
    client_secret = get_json(secret_url, vault_token).body["value"]
    return ClientSecretCredential(os.environ["AZURE_TENANT_ID"], os.environ["HUNTING_TEST_CLIENT_ID"], client_secret)
