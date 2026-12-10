# The table plan decides the tier, and names the Logs Ingestion API would reject fail at plan time.

mock_provider "azurerm" {}
mock_provider "azapi" {}

variables {
  workspace_id      = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-test/providers/Microsoft.OperationalInsights/workspaces/log-test"
  resource_group_id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-test"
  location          = "francecentral"
  columns = [
    { name = "TimeGenerated", type = "datetime" },
    { name = "Message", type = "string" },
  ]
}

run "lake_only_table_uses_the_auxiliary_plan" {
  command = plan

  variables {
    table_name = "Archive_CL"
    plan       = "Auxiliary"
    rule_name  = "dcr-archive-test"
  }

  assert {
    condition     = azapi_resource.table.body.properties.plan == "Auxiliary"
    error_message = "A lake-only table has the Auxiliary plan."
  }
  assert {
    condition     = azapi_resource.table.body.properties.schema.columns[0].type == "dateTime"
    error_message = "The table API needs the dateTime spelling."
  }
}

run "long_rule_name_is_refused" {
  command = plan

  variables {
    table_name = "Archive_CL"
    plan       = "Auxiliary"
    rule_name  = "dcr-archive-sentinel-lake-poc-117e8821"
  }

  expect_failures = [var.rule_name]
}

run "table_name_without_suffix_is_refused" {
  command = plan

  variables {
    table_name = "Archive"
    plan       = "Analytics"
    rule_name  = "dcr-archive-test"
  }

  expect_failures = [var.table_name]
}
