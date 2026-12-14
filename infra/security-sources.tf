# Lake data, stage 2: one custom table per security source of the test estate (network devices, security tools, hosts,
# infrastructure), described in security-sources.json and shared with the generator (scripts/test-data/load_security_sources.py).
# Most sources are lake only; alerts, email and Windows security events stay in the Analytics tier. Generic names:
# the column layouts follow the usual Sentinel tables (CommonSecurityLog, Syslog, SecurityEvent).

locals {
  security_sources_file = jsondecode(file("${path.module}/security-sources.json"))
  security_sources      = { for source in local.security_sources_file.sources : source.key => source }
}

module "security_sources" {
  source   = "./modules/custom-log-table"
  for_each = local.security_sources

  table_name           = each.value.table
  plan                 = each.value.plan
  total_retention_days = 365
  # Direct rules allow 30 characters (GOTCHAS G20): source keys are at most 12 characters.
  rule_name            = "dcr-${each.key}-${local.token}"
  workspace_id         = azurerm_log_analytics_workspace.sentinel.id
  resource_group_id    = azurerm_resource_group.main.id
  location             = var.location
  tags                 = local.tags
  publisher_object_ids = local.scenario_publishers
  columns              = local.security_sources_file.families[each.value.family]
  description          = each.value.description
}

# One value for the loader: per source key, where and how to send its rows.
output "SECURITY_SOURCES_INGESTION" {
  value = jsonencode({
    for key, table in module.security_sources : key => {
      endpoint = table.ingestion_endpoint
      rule_id  = table.rule_immutable_id
      stream   = table.stream_name
    }
  })
}
