<p align="center">
  <img src="docs/assets/logo.svg" width="110" alt="FlowLedger logo">
</p>

<h1 align="center">FlowLedger</h1>

<p align="center">
  <a href="https://github.com/daworld10/flowledger/actions/workflows/ci.yml"><img src="https://github.com/daworld10/flowledger/actions/workflows/ci.yml/badge.svg" alt="ci"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-blue?style=flat-square" alt="MIT license"></a>
  <img src="https://img.shields.io/badge/data-synthetic%20only-orange?style=flat-square" alt="synthetic data only">
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Python-3776AB?logo=python&logoColor=white&style=flat-square" alt="Python">
  <img src="https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white&style=flat-square" alt="FastAPI">
  <img src="https://img.shields.io/badge/PostgreSQL-4169E1?logo=postgresql&logoColor=white&style=flat-square" alt="PostgreSQL">
  <img src="https://img.shields.io/badge/Apache%20Kafka-231F20?logo=apachekafka&logoColor=white&style=flat-square" alt="Apache Kafka">
  <img src="https://img.shields.io/badge/dbt-FF694B?logo=dbt&logoColor=white&style=flat-square" alt="dbt">
  <img src="https://img.shields.io/badge/React-20232A?logo=react&logoColor=61DAFB&style=flat-square" alt="React">
  <img src="https://img.shields.io/badge/TypeScript-3178C6?logo=typescript&logoColor=white&style=flat-square" alt="TypeScript">
  <img src="https://img.shields.io/badge/Docker-2496ED?logo=docker&logoColor=white&style=flat-square" alt="Docker">
  <img src="https://img.shields.io/badge/AWS-232F3E?style=flat-square" alt="AWS">
</p>

**Quick links:** [Demo video](docs/demo/FlowLedger_demo_captioned.mp4) · [Screenshots](#screenshots) · [Project status and verified results](PROJECT_STATUS.md) · [Design decisions and limits](DECISIONS.md)

A **synthetic** payment-operations application built as an independent portfolio project. It shows how payment commands become reliable events, live operational views, advisory risk flags, an archive, settlement reconciliation with an audit trail, and historical reporting.

**There is no real payment processing, banking connection, customer data or money movement. All data is synthetic.** Amounts are payment volume in USD cents, not revenue.

## Architecture

```mermaid
flowchart LR
    CMD["Synthetic payment commands"] --> API["FastAPI payment service"]
    API --> PG[("PostgreSQL<br/>payments + outbox<br/>same transaction")]
    PG --> PUB["Outbox publisher"]
    PUB --> K{{"Kafka<br/>payment-events<br/>3 partitions, 1 broker"}}
    K --> A["Payment-state consumer"] --> RM[("Event history +<br/>read models")]
    K --> B["Risk rules consumer<br/>(advisory flags)"] --> RK[("Risk evaluations")]
    K --> C["Archive consumer"] --> S3[("Private S3<br/>raw events")]
    SF["Synthetic settlement files"] --> S3b[("Private S3<br/>settlement/")]
    S3b --> REC["Reconciliation worker"] --> RC[("Matches, exceptions,<br/>append-only audit")]
    RM & RK & RC --> DBT["dbt (on demand)"] --> RP[("reporting schema")]
    RM & RK & RC & RP --> API2["FastAPI read/report endpoints"] --> UI["React + TypeScript UI"]
```

Authoritative payment state is kept separate from consumer-built read models. The three Kafka consumers use independent consumer groups.

## What is implemented and verified

Evidence files are in `tests/results/`; `PROJECT_STATUS.md` records what is verified and what is not.

- **Payments API** with request idempotency, integer-cent USD amounts and a transactional outbox (state and event commit together).
- **Kafka pipeline** with an outbox publisher (handles the crash window after publishing, before recording success), a payment-state consumer with processed-event bookkeeping committed in the same transaction as its effects, and offsets committed only after durable work. Duplicate delivery is assumed; this is **not** claimed to be end-to-end exactly-once.
- **Advisory risk rules** with rule version and reasons. Flags are advisory and are not fraud detection.
- **Raw-event archive** to private S3 with event/offset lineage.
- **Settlement reconciliation**: matches, missing, duplicate, amount-difference, unexpected and invalid lines; idempotent reprocessing; exception resolution that preserves the original discrepancy and appends audit records.
- **dbt reporting** (PostgreSQL adapter) in a separate `reporting` schema; metric definitions in `analytics/METRICS.md`.
- **React UI**: payments, detail, totals, risk, reconciliation, exceptions, historical reports; bounded polling with freshness and synthetic-data labels.
- **Operations**: `/ops/status` (outbox backlog, exact per-consumer lag, dead letters, API counters, ok/attention flag) and bounded structured API logs.

### Measured results (one run each, not capacity claims)

| Check | Result |
|---|---|
| Unit tests | 18 passed |
| Integration tests (against the running stack) | 11 passed |
| dbt build | 43 of 43 passed (6 table models, 8 views, 29 tests) |
| CI (GitHub Actions: Python tests, frontend build) | green on the five most recent runs (checked 2026-12-11; `tests/results/phase8_ci_runs.txt`) |
| Backup/restore | pg_dump restored to a scratch DB; all 28 tables had identical row counts |
| Stack restart | all services recovered; outbox and processed-event counts matched the pre-restart values and consumer lag was 0 |
| Bounded workload (200 payments, one client on the same server) | ~53 payments/s send rate; API latency p50 18.7 ms, p95 31.5 ms, max 40.3 ms; fully processed 7.9 s after the last request; payments, outbox, and both consumers' processed-event tables each grew by exactly 200 |

## Limitations (see `DECISIONS.md`)

- Single EC2 server, single Kafka broker, single PostgreSQL instance: **not highly available**.
- The demo is run only when needed; it is not an always-on public deployment.
- Backups are manual and stored on the same server; the S3 archive is the long-lived event copy.
- No automated tests for the consumers' internals, risk rules or React components yet; the archive consumer's lag is visible only through Kafka tooling.
- No alert delivery or metrics server; API request counters reset on restart.
- Fixture settlement files cover only two synthetic days (2026-10-30 and 2026-12-11).

## Running it remotely

Nothing is meant to run on a laptop. Use an AWS EC2 Linux host with Docker and Docker Compose (the project was developed on one `m7i-flex.large` under the AWS Free plan, with VS Code Remote-SSH).

```bash
git clone <this repo> && cd flowledger/infrastructure
cp .env.example .env        # fill in placeholder values; never commit .env
docker compose up -d --build
```

All published ports (UI, API, PostgreSQL) are bound to `127.0.0.1` on the server; reach the UI through an SSH port forward. Kafka is reachable only on the Docker network. On-demand jobs:

```bash
docker compose run --rm dbt build           # historical models + tests
docker compose run --rm reconciler          # settlement reconciliation worker
```

The synthetic traffic generator is off by default. Tests: `tests/unit` and `tests/integration` (pytest, see `requirements-dev.txt`); CI is in `.github/workflows/ci.yml`.

## Repository layout

`backend/` FastAPI app · `workers/` outbox publisher, consumers, reconciliation · `frontend/` React + TypeScript · `database/migrations/` SQL migrations · `analytics/` dbt project · `infrastructure/` Docker Compose files · `tests/` unit, integration, load script, fixtures, recorded results · `PROJECT_STATUS.md` · `DECISIONS.md`

## Cost

Built to a strict $0 out-of-pocket budget on the AWS Free plan: the server runs only during development and demonstration sessions, then is stopped.

## S3 setup (archive and settlement files)

The raw-event archive and settlement files use one **private** S3 bucket (no public access). Set your own bucket name as `ARCHIVE_BUCKET` in `infrastructure/archive.yml` and `infrastructure/recon.yml` (region `us-east-2` in this project). The EC2 instance uses an IAM instance role limited to the `archive/` and `settlement/` prefixes of that bucket, so **no AWS access keys appear in any file**. Raw events go under `archive/`; synthetic settlement files go under `settlement/`.

## Screenshots

Captured from the running application with synthetic data only (headless browser against the deployed stack; the 238 PENDING payments come mostly from the bounded 200-payment workload, which was not given simulated outcomes).

| Page | Image |
|---|---|
| Payments and operational totals | `docs/screenshots/01-payments.png` |
| Advisory risk flags | `docs/screenshots/02-risk-flags.png` |
| Settlement reconciliation runs | `docs/screenshots/03-reconciliation.png` |
| Reconciliation exceptions | `docs/screenshots/04-exceptions.png` |
| Historical reports (dbt-backed) | `docs/screenshots/05-reports.png` |

![Payments](docs/screenshots/01-payments.png)
![Reconciliation](docs/screenshots/03-reconciliation.png)

## Demo video

[`docs/demo/FlowLedger_demo_captioned.mp4`](docs/demo/FlowLedger_demo_captioned.mp4) — a 4 min 35 s screen recording of the running application (synthetic data only), with text captions and no audio. It shows live payment totals updating while 50 demo payments arrive, advisory risk flags, settlement reconciliation runs, exceptions, resolving two exceptions with audit history, and a dbt rebuild updating the Reports page. The recording was edited only to add captions and crop empty page space. It is a walkthrough, not a performance test.

## License

MIT. See [LICENSE](LICENSE). This is an independent portfolio project using synthetic data only.
