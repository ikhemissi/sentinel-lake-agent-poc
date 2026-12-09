# The Microsoft Sentinel (SIEM) workspace the agent investigates: its Analytics tier, and the source of the data lake
# once it is connected to the Defender portal as the primary workspace (a portal step, see docs/experiments/00).
# Separate from the telemetry workspace (monitoring.tf) so the agent's own traces are not Sentinel-billed or mixed with
# the security data it reads.

resource "azurerm_log_analytics_workspace" "sentinel" {
  name                = "log-siem-${var.environment_name}-${local.token}"
  resource_group_name = azurerm_resource_group.main.name
  location            = var.location
  sku                 = "PerGB2018"
  # Sentinel includes 90 days of Analytics-tier retention at no extra charge: https://learn.microsoft.com/azure/sentinel/billing
  retention_in_days = 90
  tags              = local.tags
}

resource "azurerm_sentinel_log_analytics_workspace_onboarding" "sentinel" {
  workspace_id = azurerm_log_analytics_workspace.sentinel.id
}

output "SENTINEL_WORKSPACE_ID" { value = azurerm_log_analytics_workspace.sentinel.id }
output "SENTINEL_WORKSPACE_NAME" { value = azurerm_log_analytics_workspace.sentinel.name }
# The workspace (customer) ID the Log Analytics query API takes.
output "SENTINEL_WORKSPACE_CUSTOMER_ID" { value = azurerm_log_analytics_workspace.sentinel.workspace_id }
