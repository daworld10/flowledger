# Decisions

1. Fixed stack: Python/FastAPI, React/TypeScript, PostgreSQL, Kafka, Docker Compose, AWS EC2 + private S3, dbt, GitHub Actions.
2. Server: m7i-flex.large (8 GiB). Smaller free-plan types (1-2 GiB) cannot hold PostgreSQL, Kafka, workers, and dbt together.
3. One Kafka broker and one PostgreSQL instance: a portfolio demo, not highly available.
4. Earlier planning docs (Snowflake, Kafka Connect) are superseded and removed; they remain in git history.
5. Deploy key scoped to this repo only. Private key stays on the server.
6. Free plan ends after 6 months or when credits run out; export code, screenshots, test evidence, and demo video before then.
7. Stop server to pause compute (disk keeps using credits); terminate to remove it.

## Phase 3 decisions
- One Kafka broker (KRaft, apache/kafka:3.8.0), 3 partitions, replication factor 1, 24h retention. Not highly available; demonstration only.
- Messages keyed by payment ID so one payment's events stay ordered in one partition.
- At-least-once delivery. The consumer dedupes with projection.processed_events, written in the same DB transaction as its effects; Kafka offsets are committed only after that transaction commits.
- Malformed messages are stored in projection.dead_letters with raw value and error, not dropped.
- event_history is append-only (trigger); the read model is rebuildable from it.
- Worker services live in infrastructure/workers.yml, enabled through COMPOSE_FILE in the uncommitted infrastructure/.env.

## Phase 5a decisions (risk rules)
- Rules use event time, thresholds are fixed constants with explicit versions: R1 amount >= $1,000.00; R2 3+ payments from one merchant within 60s; R3 same merchant and amount 2+ within 10 minutes. They are advisory flags only.
- The risk consumer keeps its own facts table (risk.payment_facts), so it does not depend on another consumer's tables.
- Found by testing: payments are keyed by payment ID, so one merchant's events spread over partitions and arrive in any order. Evaluating each event once on arrival missed flags (run 1). Fix: on each arrival, re-evaluate that merchant's events within +/-10 minutes; a changed outcome is appended as a new revision (risk.evaluations is append-only by convention, risk.current_evaluations shows the latest). Results are order-independent once the events have been processed; a flag can appear later than the event itself.

## Phase 5b decisions (archive)
- Objects are keyed by partition and first offset, with lineage in every line; a re-written batch overwrites instead of duplicating. A crash between write and commit can leave an overlapping object; verify.py reports overlaps, it does not hide them.
- Offsets are committed only after S3 confirms the write; failed writes seek back and retry, bounded (10 consecutive failures, then exit).
- AWS access uses an EC2 instance role (flowledger-ec2-archive-role) with one policy limited to s3:PutObject/GetObject on archive/* and s3:ListBucket for the archive/ prefix of the one bucket. The instance metadata hop limit is 2 so containers can reach the role credentials (IMDSv2 still required). Phase 6 will need a separate prefix added to the policy.
- Kafka retention is 24h on a single broker, so the S3 archive is the only long-lived raw copy.

## Phase 6 prerequisite decisions
- Payment outcomes are simulated by explicit API commands (capture, fail, refund), each idempotent and each writing state plus its outbox event in one transaction. Refund ids are derived deterministically from merchant + idempotency key so replays find the original refund.
- A fully refunded payment stays CAPTURED (the schema has no REFUNDED status); refunded_cents on the read model and the movements ledger carry the refund state.
- projection.movements is the "expected money" ledger for reconciliation: movement_id = causing event_id (replay-safe), append-only by trigger, rebuildable from preserved history with projection.backfill_movements().
- Unknown event types are stored in the immutable history and otherwise ignored (never dead-lettered).

## Phase 6 reconciliation decisions — 2026-10-30
- Scope: one settlement file = one merchant + one UTC day; expected movements come from projection.movements (captures matched by payment id, refunds by refund id, exact amount).
- File identity is the SHA-256 of its bytes; re-reading identical bytes reuses the stored file and lines.
- Exception identity is a deterministic key (type + file + line number or movement id), so reprocessing cannot duplicate exceptions.
- Exceptions, lines, matches and audit events are append-only (triggers); status is derived from the latest audit event.
- A movement can be matched once (matches.movement_id is the primary key).
- Limitation: reconciliation is an on-demand one-shot container, not a scheduler.

## Phase 7 analytics decisions — 2026-11-02
- Attempt success rate reads app.payment_attempts (authoritative) and is cross-checked against de-duplicated outcome events; unfinished attempts are excluded.
- Money metrics read the movements ledger (movement_id is its primary key); event history is de-duplicated by event_id in staging as a second guard.
- Reconciliation match rate only counts merchant-days that have an ingested settlement file; settlement delay is the synthetic file-ingestion delay, not a bank delay.
- Open exceptions is a snapshot at dbt run time. dbt runs on demand in a one-shot container; there is no scheduler.
- Limitation: fixture data covers one day, so trend charts are thin.

## Phase 8 observability decisions — 2026-11-17
- Metrics are a JSON snapshot endpoint backed by SQL, not a metrics server; consumer lag is computed exactly from the outbox and processed-event tables (outbox id equals event id), which also makes it testable without Kafka client libraries in the API.
- Logs stay small on purpose: successful fast requests are counted, not logged.
- Limitation: single-broker, single-instance demonstration; no high availability and no alert delivery.

## Phase 8 observability decisions — 2026-11-17
- Metrics are a JSON snapshot endpoint backed by SQL, not a metrics server; consumer lag is computed exactly from the outbox and processed-event tables (outbox id equals event id), which also makes it testable without Kafka client libraries in the API.
- Logs stay small on purpose: successful fast requests are counted, not logged.
- Limitation: single-broker, single-instance demonstration; no high availability and no alert delivery.
