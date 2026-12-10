# Demo runbook

A step-by-step script to show the results, written so that someone else can run it.

## Before the demo

- [ ] Environment up: `az resource list -g rg-<env> -o table` lists the SIEM workspace (`log-siem-…`) with Sentinel.
- [ ] Defender portal: Settings → Microsoft Sentinel → SIEM workspaces shows the workspace **Connected** and **Primary**.
- [ ] VS Code: the Sentinel MCP server `https://sentinel.microsoft.com/mcp/triage` is added and signed in; `FetchAdvancedHuntingTablesOverview` answers.
- [ ] Test data loaded at least **2 hours** before the demo (new tables and lake data take 90 to 120 minutes, G5).
- [ ] Agent steps: TODO (once the agent exists).

## Steps

| # | Do | Show | Say |
|---|---|---|---|
| 1 | TODO | TODO | TODO |

## If something fails

TODO: fallbacks (recorded outputs, screenshots).
