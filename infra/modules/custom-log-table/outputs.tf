output "table_name" { value = azapi_resource.table.name }
output "stream_name" { value = local.stream_name }
output "rule_id" { value = azapi_resource.rule.id }
output "rule_immutable_id" { value = azapi_resource.rule.output.properties.immutableId }
output "ingestion_endpoint" { value = azapi_resource.rule.output.properties.endpoints.logsIngestion }
