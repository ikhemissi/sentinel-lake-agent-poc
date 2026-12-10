# A test app registration that stands in for the agent identity until the hosted agent exists: it has the same
# permissions the agent will need (Graph ThreatHunting.Read.All, read roles on the SIEM workspace), so the app-only lake
# path (ADR-0001, ADR-0002) can be tested from a laptop now. Its secret is short-lived and stays in Key Vault; the
# agent itself uses no secret. Remove this file once the agent identity has been tested (experiment 01).

data "azuread_service_principal" "microsoft_graph" {
  client_id = "00000003-0000-0000-c000-000000000000"
}

locals {
  # Microsoft Graph application permission "ThreatHunting.Read.All".
  threat_hunting_read_all_role_id = "dd98c7f5-2d42-42d3-a0e4-633161547251"
}

resource "azuread_application" "hunting_test" {
  display_name = "sentinel-lake-poc-hunting-test-${var.environment_name}"
  owners       = [data.azurerm_client_config.current.object_id]

  required_resource_access {
    resource_app_id = data.azuread_service_principal.microsoft_graph.client_id
    resource_access {
      id   = local.threat_hunting_read_all_role_id
      type = "Role"
    }
  }
}

resource "azuread_service_principal" "hunting_test" {
  client_id = azuread_application.hunting_test.client_id
  owners    = [data.azurerm_client_config.current.object_id]
}

# Assigning the app role is the admin consent; it needs Global Administrator or Privileged Role Administrator.
resource "azuread_app_role_assignment" "hunting_test_threat_hunting" {
  app_role_id         = local.threat_hunting_read_all_role_id
  principal_object_id = azuread_service_principal.hunting_test.object_id
  resource_object_id  = data.azuread_service_principal.microsoft_graph.object_id
}

resource "azurerm_role_assignment" "hunting_test_workspace" {
  for_each             = toset(["Log Analytics Reader", "Microsoft Sentinel Reader"])
  scope                = azurerm_log_analytics_workspace.sentinel.id
  role_definition_name = each.value
  principal_id         = azuread_service_principal.hunting_test.object_id
}

resource "time_offset" "hunting_test_secret_expiry" {
  offset_days = 7
}

resource "azuread_application_password" "hunting_test" {
  application_id = azuread_application.hunting_test.id
  display_name   = "spike test, 7 days"
  end_date       = time_offset.hunting_test_secret_expiry.rfc3339
}

resource "azurerm_key_vault_secret" "hunting_test_secret" {
  name            = "hunting-test-client-secret"
  key_vault_id    = module.key_vault.id
  value           = azuread_application_password.hunting_test.value
  expiration_date = time_offset.hunting_test_secret_expiry.rfc3339
}

output "HUNTING_TEST_CLIENT_ID" { value = azuread_application.hunting_test.client_id }
output "HUNTING_TEST_SECRET_NAME" { value = azurerm_key_vault_secret.hunting_test_secret.name }
