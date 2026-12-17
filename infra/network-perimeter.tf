# A network security perimeter around the POC's PaaS resources (ADR-0007, Q2.5): the default network boundary of this
# project, chosen over virtual networks because every client is outside any network (the hosted agent's egress is
# Microsoft-managed, the deployer works from a laptop). Members start in transition mode ("Learning"): the perimeter
# logs what enforcement would deny, without denying; a member is enforced once its logs show only expected callers.
# The MCP server's function app isn't a perimeter resource: it stays public behind Easy Auth.

variable "network_perimeter_enforced_members" {
  description = "Perimeter members to enforce, comma-separated keys of local.network_perimeter_members (NETWORK_PERIMETER_ENFORCED_MEMBERS); the others stay in transition mode."
  type        = string
  default     = ""
}

locals {
  network_perimeter_members = {
    "key-vault"          = module.key_vault.id
    "mcp-server-storage" = module.mcp_server_storage.id
    # Not Foundry nor the telemetry workspace: the hosted agent reaches both from Microsoft-managed addresses that no
    # rule can name (only region-wide AzureCloud tags), so enforcing them stopped the agent (ADR-0007, test I1).
    # Not the SIEM workspace: Sentinel queries it about hourly from addresses covered only by region-wide AzureCloud
    # tags, so it can't be enforced (ADR-0007, test I2).
  }
  network_perimeter_enforced = [
    for key in split(",", var.network_perimeter_enforced_members) : trimspace(key) if trimspace(key) != ""
  ]
}

# The address the deployer reaches Azure from, read at each plan: it changes with the network the laptop is on.
data "http" "deployer_ip_address" {
  url = "https://api.ipify.org"

  lifecycle {
    postcondition {
      condition     = self.status_code == 200 && can(cidrhost("${trimspace(self.response_body)}/32", 0))
      error_message = "Could not read the deployer's public IPv4 address from api.ipify.org."
    }
  }
}

resource "azurerm_network_security_perimeter" "main" {
  name                = "nsp-${var.environment_name}-${local.token}"
  resource_group_name = azurerm_resource_group.main.name
  location            = var.location
  tags                = local.tags
}

resource "azurerm_network_security_perimeter_profile" "poc" {
  name                          = "sentinel-poc-clients"
  network_security_perimeter_id = azurerm_network_security_perimeter.main.id
}

# This subscription's managed identities (e.g. the MCP server's identity for its storage and telemetry).
resource "azurerm_network_security_perimeter_access_rule" "from_subscription" {
  name                                  = "from-this-subscription"
  network_security_perimeter_profile_id = azurerm_network_security_perimeter_profile.poc.id
  direction                             = "Inbound"
  subscription_ids                      = ["/subscriptions/${var.subscription_id}"]
}

# The deployer: Terraform, azd deploy, the test-data and check scripts.
resource "azurerm_network_security_perimeter_access_rule" "from_deployer" {
  name                                  = "from-the-deployer"
  network_security_perimeter_profile_id = azurerm_network_security_perimeter_profile.poc.id
  direction                             = "Inbound"
  address_prefixes                      = ["${trimspace(data.http.deployer_ip_address.response_body)}/32"]
}

resource "azurerm_network_security_perimeter_association" "members" {
  for_each                              = local.network_perimeter_members
  name                                  = each.key
  network_security_perimeter_profile_id = azurerm_network_security_perimeter_profile.poc.id
  resource_id                           = each.value
  access_mode                           = contains(local.network_perimeter_enforced, each.key) ? "Enforced" : "Learning"

  # The rules first: an enforced association without them would cut every client off for a moment.
  depends_on = [
    azurerm_network_security_perimeter_access_rule.from_subscription,
    azurerm_network_security_perimeter_access_rule.from_deployer,
  ]
}

# The perimeter's access logs (allowed and would-be-denied calls, with the caller) go to the telemetry workspace: they
# decide which members can be enforced (ADR-0007 tests I1-I3).
resource "azurerm_monitor_diagnostic_setting" "network_perimeter" {
  name                       = "access-logs"
  target_resource_id         = azurerm_network_security_perimeter.main.id
  log_analytics_workspace_id = module.monitoring.log_analytics_workspace_id

  enabled_log {
    category_group = "allLogs"
  }
}

output "NETWORK_PERIMETER_NAME" { value = azurerm_network_security_perimeter.main.name }
