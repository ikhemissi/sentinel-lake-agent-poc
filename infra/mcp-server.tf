# The Sentinel investigation tools as an MCP server (ADR-0005, services/mcp-server/mcp_server.py): a self-hosted MCP server on Azure
# Functions Flex Consumption, behind Easy Auth (Entra). Only principals assigned its app role get a token for it: the
# agent identity (assigned in its postdeploy hook) and the deployer, for tests. Pass-through identity: the server holds
# no Sentinel permission; its own identity only reaches its host storage and code package, and publishes telemetry.

variable "mcp_server_caller_client_ids" {
  description = "Client ids of further callers of the MCP server, comma-separated: the agent identity, set by its postdeploy hook (infra/scripts/grant-sentinel-investigator.sh)."
  type        = string
  default     = ""
}

locals {
  mcp_server_name = "func-mcp-${var.environment_name}-${local.token}"
  # Azure CLI's well-known client id: pre-authorized so the deployer can get a token for the server with
  # `az account get-access-token --resource api://...` without a consent prompt.
  azure_cli_client_id = "04b07795-8ddb-461a-bbee-02f9e1bf7b46"
  mcp_server_caller_client_ids = [
    for client_id in split(",", var.mcp_server_caller_client_ids) : trimspace(client_id) if trimspace(client_id) != ""
  ]
}

resource "random_uuid" "mcp_server_role_id" {}
resource "random_uuid" "mcp_server_scope_id" {}

resource "azuread_application" "mcp_server" {
  display_name = "sentinel-lake-poc-mcp-server-${var.environment_name}"
  owners       = [data.azurerm_client_config.current.object_id]

  api {
    # v2 tokens carry the client id as audience, whatever the caller asks for.
    requested_access_token_version = 2

    # For a signed-in user (the deployer's tests through Azure CLI); applications use the app role below.
    oauth2_permission_scope {
      id                         = random_uuid.mcp_server_scope_id.result
      value                      = "user_impersonation"
      type                       = "User"
      enabled                    = true
      admin_consent_display_name = "Call the Sentinel investigation MCP server"
      admin_consent_description  = "Call the Sentinel investigation MCP server as the signed-in user."
    }
  }

  app_role {
    id                   = random_uuid.mcp_server_role_id.result
    value                = "Investigate"
    display_name         = "Call the Sentinel investigation MCP server"
    description          = "Call the tools of the Sentinel investigation MCP server."
    allowed_member_types = ["Application", "User"]
    enabled              = true
  }

  # The identifier URI holds the client id, so it is set by azuread_application_identifier_uri below.
  lifecycle {
    ignore_changes = [identifier_uris]
  }
}

resource "azuread_application_identifier_uri" "mcp_server" {
  application_id = azuread_application.mcp_server.id
  identifier_uri = "api://${azuread_application.mcp_server.client_id}"
}

resource "azuread_application_pre_authorized" "mcp_server_azure_cli" {
  application_id       = azuread_application.mcp_server.id
  authorized_client_id = local.azure_cli_client_id
  permission_ids       = [random_uuid.mcp_server_scope_id.result]
}

resource "azuread_service_principal" "mcp_server" {
  client_id = azuread_application.mcp_server.client_id
  owners    = [data.azurerm_client_config.current.object_id]
  # Entra issues a token for the server only to the principals assigned its app role.
  app_role_assignment_required = true
}

resource "azuread_app_role_assignment" "mcp_server_deployer" {
  app_role_id         = random_uuid.mcp_server_role_id.result
  principal_object_id = data.azurerm_client_config.current.object_id
  resource_object_id  = azuread_service_principal.mcp_server.object_id
}

# Host storage and the code package, reached with the app's identity (no shared keys).
module "mcp_server_storage" {
  source              = "./modules/storage-account"
  name                = "stmcp${local.compact_name}${local.token}"
  resource_group_name = azurerm_resource_group.main.name
  location            = var.location
  tags                = local.tags
}

module "mcp_server" {
  source                                 = "./modules/function-app-flex"
  name                                   = local.mcp_server_name
  plan_name                              = "asp-mcp-${var.environment_name}-${local.token}"
  resource_group_id                      = azurerm_resource_group.main.id
  resource_group_name                    = azurerm_resource_group.main.name
  location                               = var.location
  tags                                   = local.tags
  azd_service_name                       = "sentinel-mcp-server"
  storage_account_id                     = module.mcp_server_storage.id
  storage_account_name                   = module.mcp_server_storage.name
  storage_blob_endpoint                  = module.mcp_server_storage.primary_blob_endpoint
  deployment_container_name              = "deployment-package"
  runtime_name                           = "python"
  runtime_version                        = "3.13"
  application_insights_connection_string = module.monitoring.application_insights_connection_string
  app_settings = {
    # The remote build installs requirements.txt here; a custom handler's plain `python` does not add it to the path,
    # as Microsoft's MCP sample on Functions does (Azure-Samples/mcp-sdk-functions-hosting-python, infra/main.bicep).
    PYTHONPATH                     = "/home/site/wwwroot/.python_packages/lib/site-packages"
    OTEL_SERVICE_NAME              = "sentinel-mcp-server"
    SENTINEL_WORKSPACE_ID          = azurerm_log_analytics_workspace.sentinel.id
    SENTINEL_WORKSPACE_CUSTOMER_ID = azurerm_log_analytics_workspace.sentinel.workspace_id
  }
  role_assignments = {
    telemetry = { scope = module.monitoring.application_insights_id, role = "Monitoring Metrics Publisher" }
  }
}

# Easy Auth: the platform checks the caller's Entra token (issuer, audience) before a request reaches the server.
# An update, not a resource: every app already has its authsettingsV2 child, which azapi_resource would have to import.
resource "azapi_update_resource" "mcp_server_auth" {
  type      = "Microsoft.Web/sites/config@2024-04-01"
  name      = "authsettingsV2"
  parent_id = module.mcp_server.id

  body = {
    properties = {
      platform = { enabled = true }
      globalValidation = {
        requireAuthentication       = true
        unauthenticatedClientAction = "Return401"
      }
      httpSettings = { requireHttps = true }
      identityProviders = {
        azureActiveDirectory = {
          enabled = true
          registration = {
            clientId     = azuread_application.mcp_server.client_id
            openIdIssuer = "https://login.microsoftonline.com/${data.azurerm_client_config.current.tenant_id}/v2.0"
          }
          validation = {
            allowedAudiences = [azuread_application.mcp_server.client_id, "api://${azuread_application.mcp_server.client_id}"]
            # The client applications whose tokens are accepted (the token's azp or appid). With an empty list, valid
            # tokens from Azure CLI got 403 (GOTCHAS G30): list every caller.
            defaultAuthorizationPolicy = {
              allowedApplications = concat(
                [azuread_application.mcp_server.client_id, local.azure_cli_client_id],
                local.mcp_server_caller_client_ids
              )
            }
          }
        }
      }
      login = { tokenStore = { enabled = false } }
    }
  }
}

output "MCP_SERVER_URL" { value = "${module.mcp_server.url}/mcp" }
output "MCP_SERVER_AUDIENCE" { value = "api://${azuread_application.mcp_server.client_id}" }
output "MCP_SERVER_APP_ROLE_ID" { value = random_uuid.mcp_server_role_id.result }
output "MCP_SERVER_PRINCIPAL_ID" { value = azuread_service_principal.mcp_server.object_id }
output "MCP_SERVER_AUTH_SETTINGS_ID" { value = azapi_update_resource.mcp_server_auth.id }
