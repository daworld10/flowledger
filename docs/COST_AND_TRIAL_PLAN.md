# Cost, eligibility, and trial plan (M0 draft)

Date: 2026-10-28. **Draft for approval. No account exists, nothing is provisioned, and no price below has been checked in an AWS or Snowflake console.** Prices come from third-party listings that cite AWS rates and must be re-verified.

## Policy

$0 out of pocket. Use only legitimately eligible credits and free-plan benefits. No always-on public demo; bounded on-demand sessions plus a recorded walkthrough. If the scope does not fit the credits, stop and bring the conflict to the user. Do not silently drop Kafka or Connect. AWS and Snowflake credits are separate.

## Account worksheet

| Field | AWS | Snowflake |
|---|---|---|
| Existing or prior account | None (user-stated) | None (user-stated) |
| Plan and restrictions | Not yet seen | Not yet seen |
| Credits displayed | Not yet seen | Not yet seen |
| Activation / expiry | Not started | Not started; activate only after M4 |
| Region | Proposed us-east-2 (Ohio) | Proposed AWS, same region |
| Card | User enters personally if asked | Not expected for trial |

## Candidate host (unverified prices)

| Item | Finding | Confidence |
|---|---|---|
| m7i-flex.large | 2 vCPU, 8 GiB, about $0.0958/hr in us-east-1 | Third-party, verify in console |
| m7i-flex.xlarge | 4 vCPU, 16 GiB, about $0.192/hr in us-east-1 | Third-party, verify |
| Free plan instance types | Sources disagree; xlarge and larger reportedly unavailable | Console is the authority |
| Public IPv4 | $0.005 per hour per address | AWS announcement |
| EBS gp3 | One source lists $0.088 per GB-month in eu-west-1 | Region-dependent, verify |

Memory is the main risk: PostgreSQL, Kafka, Connect, six Python services, and a web proxy on 8 GiB. The Snowflake v4 connector uses off-heap memory, so JVM heap should be limited to about half of available memory. Tune heaps and measure before relying on it.

## Illustrative arithmetic (placeholders, not a quote)

Credits needed = (host rate + IPv4 rate) x session hours + disk x months + S3/logs. Example: about $0.10/hr x 200 hours = about $20; a 50 GB disk at about $0.09/GB-month for 6 months = about $27. Disk bills while the host is stopped. The 200 hours is a placeholder, not a commitment.

## Snowflake

30-day trial, advertised as $400 with no billing information required. The clock matters more than the dollars. Connector v4 ingestion is advertised at 0.0037 credits per GB. Warehouse and ingestion usage must be inspected separately. Choose the lowest edition offered, an extra-small warehouse, and a short auto-suspend; credit rates still to verify. Without billing information the account may be deactivated and data deleted after the trial, so evidence must be exported first.

## Cost worksheet still required before approval

Per row: region, SKU, quantity, current price source, credit coverage, restrictions, estimated burn, uncertainty, monitoring, deletion method. Rows: compute, volumes, snapshots, public IPv4, data transfer, S3 storage and requests, logs, images, CI, Snowflake warehouse, ingestion, storage.

## Controls

Alerts are not hard caps. Stopping a VM does not remove disks, snapshots, or IPs. Snowflake resource monitors do not control every consumption type. See RUNBOOK and TEARDOWN (to be added) before provisioning.

## Verification sources

- https://aws.amazon.com/free/free-tier-faqs/
- https://aws.amazon.com/ec2/pricing/on-demand/
- https://docs.snowflake.com/en/user-guide/admin-trial-account
- https://docs.snowflake.com/en/user-guide/kafka-connector/setup-kafka
- https://docs.snowflake.com/en/user-guide/resource-monitors
