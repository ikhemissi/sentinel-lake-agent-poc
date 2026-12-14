# A lake-only test table: rows sent here exist only in the Sentinel data lake tier, never in the Analytics tier, so a
# query that returns them proves a read from the lake (experiment 00). The Sentinel portal's "Data Lake tier" is the
# Auxiliary table plan: https://learn.microsoft.com/azure/azure-monitor/logs/create-custom-table-auxiliary
# A "Direct" data collection rule carries its own Logs Ingestion endpoint, so no data collection endpoint is needed.

locals {
  lake_probe_table_name = "LakeProbe_CL"
  lake_probe_stream     = "Custom-LakeProbe_CL"
  lake_probe_columns = [
    { name = "TimeGenerated", type = "datetime" },
    { name = "ProbeId", type = "string" },
    { name = "Message", type = "string" },
  ]
}

resource "azapi_resource" "lake_probe_table" {
  type      = "Microsoft.OperationalInsights/workspaces/tables@2025-07-01"
  name      = local.lake_probe_table_name
  parent_id = azurerm_log_analytics_workspace.sentinel.id

  body = {
    properties = {
      plan                 = "Auxiliary"
      totalRetentionInDays = 365
      schema = {
        name = local.lake_probe_table_name
        # The table API spells the type "dateTime"; the data collection rule spells it "datetime".
        columns = [for column in local.lake_probe_columns : {
          name = column.name
          type = column.type == "datetime" ? "dateTime" : column.type
        }]
      }
    }
  }
}

resource "azapi_resource" "lake_probe_rule" {
  type = "Microsoft.Insights/dataCollectionRules@2023-03-11"
  # "Direct" rules allow at most 30 characters, so no environment name here.
  name      = "dcr-lakeprobe-${local.token}"
  parent_id = azurerm_resource_group.main.id
  location  = var.location
  tags      = local.tags

  body = {
    kind = "Direct"
    properties = {
      streamDeclarations = {
        (local.lake_probe_stream) = { columns = local.lake_probe_columns }
      }
      destinations = {
        logAnalytics = [{
          name                = "siem"
          workspaceResourceId = azurerm_log_analytics_workspace.sentinel.id
        }]
      }
      dataFlows = [{
        streams      = [local.lake_probe_stream]
        destinations = ["siem"]
        transformKql = "source"
        outputStream = local.lake_probe_stream
      }]
    }
  }
  response_export_values = ["properties.immutableId", "properties.endpoints.logsIngestion"]

  depends_on = [azapi_resource.lake_probe_table]
}

# The deployer sends the test rows with their own Entra identity (archive/send_lake_probe.py).
resource "azurerm_role_assignment" "deployer_lake_probe_publisher" {
  scope                = azapi_resource.lake_probe_rule.id
  role_definition_name = "Monitoring Metrics Publisher"
  principal_id         = data.azurerm_client_config.current.object_id
}

output "LAKE_PROBE_TABLE_NAME" { value = local.lake_probe_table_name }
output "LAKE_PROBE_STREAM_NAME" { value = local.lake_probe_stream }
output "LAKE_PROBE_DCR_IMMUTABLE_ID" { value = azapi_resource.lake_probe_rule.output.properties.immutableId }
output "LAKE_PROBE_INGESTION_ENDPOINT" { value = azapi_resource.lake_probe_rule.output.properties.endpoints.logsIngestion }
