---
name: unknown-incident-type
description: Playbook for incidents that no other playbook covers, such as data leaving the network, changes to infrastructure, backup or storage problems, or an unexplained outage. Don't load it for suspicious code on a host (encoded PowerShell, macros, scheduled tasks; use malicious-execution) or for an account's sign-ins (use account-activity).
---

# Incident without a specific playbook

Goal: what happened, to which systems, by whom, when, with each fact's source and tier, without stopping at the first
plausible explanation.

1. **List the entities** the question names or implies: hosts, accounts, IP addresses, domains, and named objects
   (shares, policies, jobs, services). Keep their spellings: names often appear in other forms inside messages
   (upper case, as part of a longer name).
2. **Expand each host, account, IP or domain** with `expand_to_lake`. Read every table's hit count, not only the rows
   returned: a table with a few hits for a busy host is more unusual than one with hundreds. Query the tables with
   hits that weren't detailed with `run_query`.
3. **Search the message columns too.** Entity columns hold the reporting device; the system affected is often only
   named in free text. Use `contains` for names inside messages, and search the logs of the systems that manage the
   affected ones (backup servers, hypervisors, storage, identity and privileged-access tools).
4. **Separate routine from change.** A message that repeats through the whole period is background; look for one-off
   events near the time the problem started: settings changed, disabled, enabled, deleted, large transfers, new
   destinations.
5. **Find the actor:** for each change, the account and source device; then that account's privileged sessions and
   logons around that time.
6. **Follow the actor:** search every message column for the account name (`contains`) over the same period: what else
   it changed, on which other systems (hypervisors, storage, directory), even ones the question doesn't name.
7. **Build the timeline** across sources, and say which sources you checked and found nothing in.

Never settle on a routine error as the cause before checking for a change made by an account around the same time.
