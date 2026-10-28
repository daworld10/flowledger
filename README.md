# FlowLedger

An independent portfolio project: a cloud-hosted **Financial Operations Intelligence Platform** built on **synthetic data only**. It is not employer work, it moves no real money, and it makes no production-readiness claims.

**Status: planning (Milestone M0). No code, cloud resources, or tests exist yet.** See [docs/PROJECT_STATUS.md](docs/PROJECT_STATUS.md) for the evidence-backed state.

## Planned architecture

```
Synthetic payment command service
  -> PostgreSQL authoritative state + transactional outbox (one commit)
  -> Outbox publisher -> Apache Kafka
       +-> payment-state consumer -> PostgreSQL read models
       +-> advisory risk consumer -> PostgreSQL risk results
       +-> archive consumer -> private S3 raw events
       +-> Kafka Connect / Snowflake sink -> Snowflake raw -> dbt -> marts

React + TypeScript -> FastAPI -> PostgreSQL operational projections
React historical reports -> FastAPI -> controlled Snowflake query/cache/snapshot

Synthetic settlement files -> private S3
  -> reconciliation service -> PostgreSQL matches/exceptions/audit -> FastAPI
```

Reliability stance: at-least-once delivery with idempotent consumers. Ordering is per payment key, not global. No end-to-end exactly-once claim.

## Constraints

- All servers, brokers, databases, consumers, connectors, builds, and dbt jobs run remotely. Nothing is designed to run on a developer laptop.
- Target cost is $0 out of pocket, using only legitimately eligible credits or free-plan benefits and on-demand sessions (no always-on public demo).
- Synthetic data only. No real customers, card data, or bank integrations.

## Documentation

- [docs/DECISIONS.md](docs/DECISIONS.md): decision register
- [docs/PROJECT_STATUS.md](docs/PROJECT_STATUS.md): current state and evidence
- [docs/COST_AND_TRIAL_PLAN.md](docs/COST_AND_TRIAL_PLAN.md): draft cost and eligibility worksheet

More documents (contracts, KPI definitions, security, test plan, runbook, teardown, acceptance checklist) will be added as each milestone needs them.

## License

Not chosen yet.
