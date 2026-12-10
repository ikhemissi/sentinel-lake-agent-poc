# Experiments

Numbered in the order they run; never renumbered. Copy [TEMPLATE.md](TEMPLATE.md) to `NN-<slug>.md`.

| # | Experiment | Questions | Result |
|---|---|---|---|
| 00 | [Environment](00-environment.md) | Q1.1, U3, U4, U6 | Sentinel and the lake tier ready; Data exploration and the lake KQL API answer `TenantNotFound`; Triage MCP works with a user token; lake-only rows readable after about 90 minutes |
| 01 | [App-only access to the data lake](01-app-only-lake-access.md) | Q1.1, U1, U2, U6 | Lake readable app-only through Graph advanced hunting (`ThreatHunting.Read.All`) and with a user token through Triage MCP; not through the Log Analytics API |
| 02 | [The reference question, end to end](02-reference-question.md) | Q1.2, Q1.3 | Correct answer in 53 s: incident and process events from Analytics, script from the lake, agent identity only |
