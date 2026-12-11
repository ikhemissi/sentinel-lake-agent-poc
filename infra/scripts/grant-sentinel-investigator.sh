#!/usr/bin/env bash
# azd postdeploy hook of the sentinel-investigator service: the hosted agent's identity exists only once the agent is
# deployed, so its roles are given here (ADR-0002): read the SIEM workspace (Analytics tier and table catalogue), call
# the Foundry model, publish telemetry, and the Graph application permission ThreatHunting.Read.All for the lake
# (needs Global Administrator or Privileged Role Administrator). Also lets the agent call the MCP server (ADR-0005): its
# app role, and its client id in the server's allowed applications (also saved for the next provision). Idempotent.
set -euo pipefail
: "${FOUNDRY_PROJECT_ENDPOINT:?}" "${FOUNDRY_ACCOUNT_ID:?}" "${SENTINEL_WORKSPACE_ID:?}" "${APPLICATION_INSIGHTS_ID:?}"
: "${MCP_SERVER_PRINCIPAL_ID:?}" "${MCP_SERVER_APP_ROLE_ID:?}" "${MCP_SERVER_AUTH_SETTINGS_ID:?}"

agent_name="sentinel-investigator"
graph_app_id="00000003-0000-0000-c000-000000000000"
threat_hunting_read_all="dd98c7f5-2d42-42d3-a0e4-633161547251"

principal="$(az rest --method get --resource https://ai.azure.com \
  --url "$FOUNDRY_PROJECT_ENDPOINT/agents/$agent_name?api-version=v1" \
  --query versions.latest.instance_identity.principal_id --output tsv)"

grant() {
  az role assignment create --assignee-object-id "$principal" --assignee-principal-type ServicePrincipal \
    --role "$1" --scope "$2" --output none
}
grant "Log Analytics Reader" "$SENTINEL_WORKSPACE_ID"
grant "Microsoft Sentinel Reader" "$SENTINEL_WORKSPACE_ID"
grant "Foundry User" "$FOUNDRY_ACCOUNT_ID"
grant "Monitoring Metrics Publisher" "$APPLICATION_INSIGHTS_ID"
echo "$agent_name ($principal): workspace, model and telemetry roles granted"

# Whether an agent identity can hold a Graph application permission is open (ADR-0002 B13): report, don't fail.
graph_sp="$(az ad sp show --id "$graph_app_id" --query id --output tsv)"
already="$(az rest --method get --url "https://graph.microsoft.com/v1.0/servicePrincipals/$principal/appRoleAssignments" \
  --query "length(value[?appRoleId=='$threat_hunting_read_all'])" --output tsv)"
if [[ "$already" != "0" ]]; then
  echo "$agent_name: ThreatHunting.Read.All already granted"
elif az rest --method post --url "https://graph.microsoft.com/v1.0/servicePrincipals/$graph_sp/appRoleAssignedTo" \
  --body "{\"principalId\":\"$principal\",\"resourceId\":\"$graph_sp\",\"appRoleId\":\"$threat_hunting_read_all\"}" \
  --output none; then
  echo "$agent_name: ThreatHunting.Read.All granted"
else
  echo "WARNING: $agent_name: ThreatHunting.Read.All could not be granted (see ADR-0002 B13)" >&2
fi

# The MCP server issues tokens only to principals assigned its app role (infra/mcp-server.tf).
role_assigned="$(az rest --method get --url "https://graph.microsoft.com/v1.0/servicePrincipals/$principal/appRoleAssignments" \
  --query "length(value[?appRoleId=='$MCP_SERVER_APP_ROLE_ID'])" --output tsv)"
if [[ "$role_assigned" == "0" ]]; then
  az rest --method post --url "https://graph.microsoft.com/v1.0/servicePrincipals/$MCP_SERVER_PRINCIPAL_ID/appRoleAssignedTo" \
    --body "{\"principalId\":\"$principal\",\"resourceId\":\"$MCP_SERVER_PRINCIPAL_ID\",\"appRoleId\":\"$MCP_SERVER_APP_ROLE_ID\"}" \
    --output none
fi
echo "$agent_name: MCP server app role assigned"

# Easy Auth accepts tokens only from the listed client applications; an agent identity's client id is its object id.
# Terraform reads the list from MCP_SERVER_CALLER_CLIENT_IDS on the next provision; until then, add it to the live config.
azd env set MCP_SERVER_CALLER_CLIENT_IDS "$principal"
auth_settings_url="https://management.azure.com${MCP_SERVER_AUTH_SETTINGS_ID}?api-version=2024-04-01"
az rest --method get --url "$auth_settings_url" --output json | python3 -c '
import json, sys
settings = json.load(sys.stdin)
policy = settings["properties"]["identityProviders"]["azureActiveDirectory"]["validation"]["defaultAuthorizationPolicy"]
if sys.argv[1] not in policy["allowedApplications"]:
    policy["allowedApplications"].append(sys.argv[1])
json.dump({"properties": settings["properties"]}, open("/tmp/mcp-server-auth-settings.json", "w"))
' "$principal"
az rest --method put --url "$auth_settings_url" --body @/tmp/mcp-server-auth-settings.json --output none
rm -f /tmp/mcp-server-auth-settings.json
echo "$agent_name: allowed to call the MCP server"
