# Infrastructure: one Terraform root, deployed with azd

Everything the POC runs on, in one Terraform root (`infra/`, one state). Each file is one part of the architecture;
`infra/modules/` holds reusable modules (some come from shared building blocks and stay unchanged so that their
improvements can be merged in later). azd runs the steps of `hooks/<event>/` around Terraform.

| File | Part |
|---|---|
| [main.tf](main.tf), [providers.tf](providers.tf), [main.tfvars.json](main.tfvars.json) | Resource group, tags, providers, settings mapped from azd values |
| [sentinel.tf](sentinel.tf) | The Sentinel (SIEM) workspace the agent investigates |
| [foundry.tf](foundry.tf) | Foundry project and model deployment for the agent |
| [mcp-server.tf](mcp-server.tf) | The MCP server: Flex Consumption function app, its app registration and app role, Easy Auth |
| [monitoring.tf](monitoring.tf) | Telemetry workspace and Application Insights (Entra-authenticated telemetry only) |
| [key-vault.tf](key-vault.tf) | The secrets that can't be avoided (the hunting test app's secret) |
| [scenario-data.tf](scenario-data.tf) | Test scenario tables and the analytics rule that raises incident XYZ001 |
| [security-sources.tf](security-sources.tf), [security-sources.json](security-sources.json) | 20 security-source tables with descriptions (shared with the test-data generator) |
| [lake-cost.tf](lake-cost.tf) | The 10 GB lake table for experiment 08 |
| [lake-probe.tf](lake-probe.tf), [hunting-test-app.tf](hunting-test-app.tf) | Early test resources (experiments 00 and 01; the test app also serves experiment 08); to remove after experiment 08 |
| [network-perimeter.tf](network-perimeter.tf) | Network security perimeter around Key Vault, MCP storage, both workspaces and Foundry (transition mode; `NETWORK_PERIMETER_ENFORCED_MEMBERS` enforces members), access logs to the telemetry workspace ([ADR-0007](../docs/adr/ADR-0007-network-isolation.md)) |
| [network.tf](network.tf) | No virtual network: the perimeter is the network boundary (ADR-0007) |
| [scripts/](scripts) | State backend bootstrap, model quota check, the agent's postdeploy grants |

## Why it is built this way

- **One root, one state**: one `azd provision --preview` shows every change; always read it before `azd provision`.
- **Roles of the agent identity in a postdeploy hook**: the identity exists only after `azd deploy` (G15).
- **azapi for Flex Consumption and Easy Auth**: azurerm's Flex resource breaks identity-based host storage; site
  `config` children must be updated, not created (G33).

## Use

```bash
infra/scripts/bootstrap-tfstate.sh francecentral   # if a policy closed the state account (G35)
azd provision --preview                            # read the plan: expected adds and changes only
azd provision
cd infra/modules/<module> && terraform init -backend=false && terraform test   # module tests
```
