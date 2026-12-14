# Lake query cost (Q2.3, experiment 08): one lake-only table filled with about 10 GB of firewall-style sessions, so
# that the GB analyzed by a fixed set of lake queries shows on the billing meter. Its name says what it is: the agent
# may find it through list_tables, and its rows carry no incident evidence.

module "lake_volume" {
  source               = "./modules/custom-log-table"
  table_name           = "LakeVolumeTraffic_CL"
  description          = "Cost test data (experiment 08): synthetic firewall sessions with no incident evidence, about 10 GB over 2 days."
  plan                 = "Auxiliary"
  total_retention_days = 30
  rule_name            = "dcr-lakevol-${local.token}"
  workspace_id         = azurerm_log_analytics_workspace.sentinel.id
  resource_group_id    = azurerm_resource_group.main.id
  location             = var.location
  tags                 = local.tags
  publisher_object_ids = local.scenario_publishers
  columns = [
    { name = "TimeGenerated", type = "datetime" },
    { name = "DeviceVendor", type = "string" },
    { name = "DeviceProduct", type = "string" },
    { name = "DeviceAction", type = "string" },
    { name = "SourceIP", type = "string" },
    { name = "SourceHostName", type = "string" },
    { name = "SourcePort", type = "int" },
    { name = "DestinationIP", type = "string" },
    { name = "DestinationHostName", type = "string" },
    { name = "DestinationPort", type = "int" },
    { name = "Protocol", type = "string" },
    { name = "RequestURL", type = "string" },
    { name = "SentBytes", type = "long" },
    { name = "ReceivedBytes", type = "long" },
    { name = "Message", type = "string" },
  ]
}

output "LAKE_VOLUME_INGESTION_ENDPOINT" { value = module.lake_volume.ingestion_endpoint }
output "LAKE_VOLUME_DCR_IMMUTABLE_ID" { value = module.lake_volume.rule_immutable_id }
output "LAKE_VOLUME_STREAM_NAME" { value = module.lake_volume.stream_name }
