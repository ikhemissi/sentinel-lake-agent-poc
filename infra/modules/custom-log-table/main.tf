# A custom table in a Log Analytics workspace and the Direct data collection rule that feeds it through the Logs
# Ingestion API, with the senders as Monitoring Metrics Publisher. plan = "Auxiliary" makes the table lake-only (the
# Sentinel "Data Lake tier"); "Analytics" keeps it in the Analytics tier, mirrored to the lake.

locals {
  stream_name = "Custom-${var.table_name}"
}

resource "azapi_resource" "table" {
  # azapi 2.14 doesn't know 2023-01-01-preview, the version of the Auxiliary-table documentation (GOTCHAS G21).
  type      = "Microsoft.OperationalInsights/workspaces/tables@2025-07-01"
  name      = var.table_name
  parent_id = var.workspace_id

  body = {
    properties = {
      plan                 = var.plan
      totalRetentionInDays = var.total_retention_days
      schema = {
        name        = var.table_name
        description = var.description == "" ? null : var.description
        # The table API spells the type "dateTime"; the data collection rule spells it "datetime".
        columns = [for column in var.columns : {
          name        = column.name
          type        = column.type == "datetime" ? "dateTime" : column.type
          description = column.description
        }]
      }
    }
  }

  # Leaves out descriptions that aren't set instead of sending them as null.
  ignore_null_property = true
}

resource "azapi_resource" "rule" {
  type      = "Microsoft.Insights/dataCollectionRules@2023-03-11"
  name      = var.rule_name
  parent_id = var.resource_group_id
  location  = var.location
  tags      = var.tags

  body = {
    kind = "Direct"
    properties = {
      streamDeclarations = {
        # Descriptions belong to the table, not to the rule's stream.
        (local.stream_name) = { columns = [for column in var.columns : { name = column.name, type = column.type }] }
      }
      destinations = {
        logAnalytics = [{ name = "workspace", workspaceResourceId = var.workspace_id }]
      }
      dataFlows = [{
        streams      = [local.stream_name]
        destinations = ["workspace"]
        transformKql = "source"
        outputStream = local.stream_name
      }]
    }
  }
  response_export_values = ["properties.immutableId", "properties.endpoints.logsIngestion"]

  depends_on = [azapi_resource.table]
}

resource "azurerm_role_assignment" "publishers" {
  for_each             = toset(var.publisher_object_ids)
  scope                = azapi_resource.rule.id
  role_definition_name = "Monitoring Metrics Publisher"
  principal_id         = each.value
}
