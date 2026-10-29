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
