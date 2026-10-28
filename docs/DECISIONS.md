# Decision register

Last updated: 2026-10-28. Entries describe requirements or choices, **not deployed facts**.

Status vocabulary: Confirmed (user stated), Approved-as-proposed (user approved by proceeding), Proposed, Open.

| ID | Decision | Status |
|---|---|---|
| D001 | Preserve the event-driven architecture; no batch-only substitution | Confirmed |
| D002 | All heavy runtime, build, and dbt execution is remote; laptop is access-only | Confirmed |
| D003 | PostgreSQL authoritative state plus transactional outbox in one transaction | Required |
| D004 | Payment-state consumer owns projections, not source state | Proposed; approve at contracts step |
| D005 | Risk rules are advisory, not ML, not blocking | Proposed; approve at contracts step |
| D006 | One AWS host running Docker Compose, logical services kept separate; no NAT gateway, load balancer, or Kubernetes | Approved-as-proposed; not provisioned |
| D007 | USD with integer cents in v1 | Proposed; approve before contracts |
| D008 | Historical reports in React via a controlled backend | Proposed |
| D009 | $0 out-of-pocket, on-demand demos, synthetic data only | Confirmed 2026-10-28 |
| D010 | No SAP, SAS, Oracle, Redshift, Kubernetes, or ML | Confirmed |
| D011 | Snowflake trial activated only after the streaming slice works (after M4) | Approved-as-proposed |
| D012 | At-least-once assumption plus idempotency; no system-wide exactly-once claim | Required |
| D013 | Source of historical risk and reconciliation facts in Snowflake | Open |
| D014 | Host size, versions, access strategy | Partly decided, see D015-D018 |
| D015 | Region: AWS us-east-2 (Ohio); Snowflake on AWS in the same region | Approved-as-proposed; final choice depends on what signup screens offer |
| D016 | Start on the AWS Free plan; test the 8 GiB host; upgrade to Paid only with explicit approval | Approved-as-proposed |
| D017 | Repository `daworld10/flowledger`, private, no license chosen yet | Approved-as-proposed; repo created by user. Verified private on 2026-10-28 (it was briefly public, and one planning-docs commit was pushed during that window; it contains no secrets or account details) |
| D018 | Code written in the Claude session; CI on GitHub-hosted runners (free limits unverified); deploys pulled onto the host via a browser-based shell | Approved-as-proposed |
| D019 | Demo access strategy (IP-restricted HTTPS with login versus recorded demo plus bounded live sessions) | Open; revisit at M3 |
| D020 | Accounts use a personal email, not university or work; university acceptable-use policy to be checked | Pending user confirmation |
| D021 | Candidate Apache Kafka 3.7.2 in KRaft mode with Snowflake Kafka connector v4; not pinned | Proposed; verify compatibility before pinning |

## New decision template

ID / date / issue / alternatives / selected option / cost and security effect / compatibility evidence / user approval / impacted files / validation required.

A trial limitation is not permission to remove Kafka, Connect, dbt, or React silently.
