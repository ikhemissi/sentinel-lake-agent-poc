---
name: malicious-execution
description: Playbook for incidents about suspicious code running on a host (encoded or hidden PowerShell, a macro, an unknown binary, a scheduled task). Load it before investigating such an incident.
---

# Malicious execution on a host

Goal: rebuild the chain from how the code arrived to what it did and whether it is still active, with each fact's tier.

1. **The incident.** Read the incident and its alerts (`SecurityIncident`, `SecurityAlert`): host, user, first time
   seen, the rule that fired.
2. **What ran.** Query the process events of the host around that time: the process tree (parent, child), command
   lines, files written. Decode or quote encoded commands exactly.
3. **How it arrived.** Look before the first process: email delivered to the user (the email gateway table: sender,
   attachment, the gateway's verdict and action; "Delivered" means it reached the mailbox), a download, a USB device,
   a remote logon. Check the Windows security events of the host: logons (4624) of the user, process creation (4688),
   scheduled tasks created (4698).
4. **The code itself.** If a script or file is involved, look for its content in archive tables.
5. **Where it connected.** Call `expand_to_lake` for the host, then for every domain and IP found: DNS lookups,
   firewall and proxy sessions (allowed or denied, bytes received = download), network detection alerts.
6. **Is it still active.** The latest connection to the same destination, persistence (scheduled tasks, services),
   other hosts that contacted the same destination.

Answer as a timeline: time, source table, tier, fact. Name what you checked and found nothing in.
