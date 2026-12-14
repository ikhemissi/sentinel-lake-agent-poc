---
name: account-activity
description: Playbook for questions about what a user or account did, logged on to or authenticated to, and for suspicious sign-in or compromised-account incidents. Load it before investigating an account.
---

# Account activity

Goal: every place the account authenticated or logged on to in the period, from every source, with each fact's tier.

1. **Endpoint logons.** Query the Windows security events for the account: event 4624 (successful logon) with its
   host and logon type (2 interactive at the console, 3 network, 10 remote desktop, 11 cached), 4625 (failed logon),
   4634 (logoff). These are often in the Analytics tier: query them with `run_query`; don't rely on the lake
   expansion alone.
2. **Network and remote access.** Call `expand_to_lake` for the user: network access control (802.1X), VPN, privileged
   access sessions, other authentication sources. For each, the target, the source device and the result.
3. **Cloud sign-ins**, if such tables exist (`list_tables` with "Signin"): applications, locations, results.
4. **Related alerts and incidents** naming the account.
5. **Cross-check:** hosts the account used against hosts in incidents; failures followed by a success; logons at
   unusual hours or from new devices.

Answer per source: what the account did, when, where, result, tier. Say explicitly which sources had no activity.
Never conclude "no logons" before querying the Windows security events.
