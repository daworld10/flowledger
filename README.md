# FlowLedger

Independent portfolio project: a synthetic payment operations application.
No real payments, banks, customers, or money movement. Synthetic data only.

Planned flow: FastAPI -> PostgreSQL (state + transactional outbox) -> outbox
publisher -> Kafka -> three independent consumers (payment-state, advisory
risk, S3 archive); settlement-file reconciliation; dbt historical reports;
React + TypeScript UI. Delivery is at-least-once with idempotent consumers;
no end-to-end exactly-once claim.

All services run remotely on one AWS EC2 server with Docker Compose.
Nothing is designed to run on a developer laptop.

Status: Phase 1 (accounts and remote workspace). No application code yet.
See PROJECT_STATUS.md for what is verified and DECISIONS.md for choices.
