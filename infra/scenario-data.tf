# The test scenario behind the reference question "Investigate the incident XYZ001 and show me the script which was
# used to trigger it" (PRD): process events in the Analytics tier, the script's content only in the lake, and an
# analytics rule that turns the encoded PowerShell command into a real Sentinel alert and incident. Custom tables with
# standard column names stand in for DeviceProcessEvents (GOTCHAS G12). Rows: scripts/test-data/load_scenario.py.

locals {
  scenario_publishers = [data.azurerm_client_config.current.object_id]
}

module "scenario_process_events" {
  source               = "./modules/custom-log-table"
  table_name           = "ScenarioProcessEvents_CL"
  description          = "Process creation events of the endpoints (DeviceProcessEvents layout): the process, its command line and its parent; one row per process start."
  plan                 = "Analytics"
  total_retention_days = 180
  rule_name            = "dcr-scnproc-${local.token}"
  workspace_id         = azurerm_log_analytics_workspace.sentinel.id
  resource_group_id    = azurerm_resource_group.main.id
  location             = var.location
  tags                 = local.tags
  publisher_object_ids = local.scenario_publishers
  columns = [
    { name = "TimeGenerated", type = "datetime" },
    { name = "ScenarioId", type = "string" },
    { name = "DeviceName", type = "string" },
    { name = "AccountName", type = "string" },
    { name = "FileName", type = "string" },
    { name = "ProcessCommandLine", type = "string" },
    { name = "InitiatingProcessFileName", type = "string" },
    { name = "SHA256", type = "string" },
  ]
}

module "scenario_script_archive" {
  source               = "./modules/custom-log-table"
  table_name           = "ScenarioScriptArchive_CL"
  description          = "Archive of script contents collected from endpoints: the script's path and full text, kept for investigations."
  plan                 = "Auxiliary"
  rule_name            = "dcr-scnscript-${local.token}"
  workspace_id         = azurerm_log_analytics_workspace.sentinel.id
  resource_group_id    = azurerm_resource_group.main.id
  location             = var.location
  tags                 = local.tags
  publisher_object_ids = local.scenario_publishers
  columns = [
    { name = "TimeGenerated", type = "datetime" },
    { name = "ScenarioId", type = "string" },
    { name = "DeviceName", type = "string" },
    { name = "ScriptPath", type = "string" },
    { name = "SHA256", type = "string" },
    { name = "ScriptContent", type = "string" },
  ]
}

resource "azurerm_sentinel_alert_rule_scheduled" "xyz001_encoded_powershell" {
  name                       = "xyz001-encoded-powershell"
  log_analytics_workspace_id = azurerm_sentinel_log_analytics_workspace_onboarding.sentinel.workspace_id
  display_name               = "XYZ001 - Encoded PowerShell command"
  description                = "Spike test rule: an encoded PowerShell command in the scenario's process events."
  severity                   = "High"
  query                      = <<-KQL
    ScenarioProcessEvents_CL
    | where FileName =~ "powershell.exe" and ProcessCommandLine has "-EncodedCommand"
    | project TimeGenerated, ScenarioId, DeviceName, AccountName, ProcessCommandLine, SHA256
  KQL
  query_frequency            = "PT5M"
  query_period               = "PT1H"
  trigger_operator           = "GreaterThan"
  trigger_threshold          = 0
  # Each run looks back one hour: without suppression, every 5-minute run raises the same alert and a new incident.
  suppression_enabled  = true
  suppression_duration = "PT1H"
  tactics              = ["Execution"]
  techniques           = ["T1059"]

  incident {
    create_incident_enabled = true
    grouping {
      enabled = false
    }
  }

  entity_mapping {
    entity_type = "Host"
    field_mapping {
      identifier  = "HostName"
      column_name = "DeviceName"
    }
  }

  entity_mapping {
    entity_type = "Account"
    field_mapping {
      identifier  = "Name"
      column_name = "AccountName"
    }
  }

  depends_on = [module.scenario_process_events]

  # Saved through the Azure CLI, the rule was auto-disabled by Sentinel ("insufficient permissions"); saved in the
  # Defender portal, it stayed enabled (GOTCHAS G41). Terraform creates it and leaves later edits to the portal.
  lifecycle {
    ignore_changes = all
  }
}

output "SCENARIO_PROCESS_INGESTION_ENDPOINT" { value = module.scenario_process_events.ingestion_endpoint }
output "SCENARIO_PROCESS_DCR_IMMUTABLE_ID" { value = module.scenario_process_events.rule_immutable_id }
output "SCENARIO_PROCESS_STREAM_NAME" { value = module.scenario_process_events.stream_name }
output "SCENARIO_SCRIPT_INGESTION_ENDPOINT" { value = module.scenario_script_archive.ingestion_endpoint }
output "SCENARIO_SCRIPT_DCR_IMMUTABLE_ID" { value = module.scenario_script_archive.rule_immutable_id }
output "SCENARIO_SCRIPT_STREAM_NAME" { value = module.scenario_script_archive.stream_name }

# Stage 1 of the lake data: firewall and network sessions, lake only, with CommonSecurityLog column names. The agent
# turns to it when the Analytics tables don't explain the incident (for example, where the script connected to).
module "scenario_network_sessions" {
  source               = "./modules/custom-log-table"
  table_name           = "ScenarioNetworkSessions_CL"
  description          = "Network sessions of the endpoints (DeviceNetworkEvents layout): remote IP, port, URL and bytes per connection."
  plan                 = "Auxiliary"
  rule_name            = "dcr-scnnet-${local.token}"
  workspace_id         = azurerm_log_analytics_workspace.sentinel.id
  resource_group_id    = azurerm_resource_group.main.id
  location             = var.location
  tags                 = local.tags
  publisher_object_ids = local.scenario_publishers
  columns = [
    { name = "TimeGenerated", type = "datetime" },
    { name = "ScenarioId", type = "string" },
    { name = "DeviceVendor", type = "string" },
    { name = "DeviceProduct", type = "string" },
    { name = "Activity", type = "string" },
    { name = "DeviceAction", type = "string" },
    { name = "SourceIP", type = "string" },
    { name = "SourceHostName", type = "string" },
    { name = "DestinationIP", type = "string" },
    { name = "DestinationHostName", type = "string" },
    { name = "DestinationPort", type = "int" },
    { name = "Protocol", type = "string" },
    { name = "RequestURL", type = "string" },
    { name = "SentBytes", type = "long" },
    { name = "ReceivedBytes", type = "long" },
  ]
}

output "SCENARIO_NETWORK_INGESTION_ENDPOINT" { value = module.scenario_network_sessions.ingestion_endpoint }
output "SCENARIO_NETWORK_DCR_IMMUTABLE_ID" { value = module.scenario_network_sessions.rule_immutable_id }
output "SCENARIO_NETWORK_STREAM_NAME" { value = module.scenario_network_sessions.stream_name }
