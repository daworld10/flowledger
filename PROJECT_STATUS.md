# Project status (updated 2026-10-29)

## Verified (with evidence in tests/results/)
- AWS Free account plan; EC2 m7i-flex.large (2 vCPU, 7.6 GiB RAM, 30 GiB disk), us-east-2.
- Security group: SSH only, from one /32 address. No database or broker ports open.
- Docker 25.0.14 and Compose v2.29.7 run on the server, not the laptop.
- Private S3 bucket created, Block all public access on (not yet used).
- PostgreSQL 16.4 in Docker, bound to 127.0.0.1 only.
- Migration 001: app schema with merchants, payments, payment_attempts, refunds, idempotency_keys, outbox_events.
- FastAPI POST /payments (USD integer cents) writes payment + outbox event in one transaction.
- tests/phase2_check.sh results: create=201; identical repeat=200 with same id and no duplicate; same key with different body=409; unknown merchant=404; invalid amount=422; DB-level failed transaction leaves counts unchanged.

## Not verified / not done
- No automated unit or integration tests yet; the failure check above is at database level only.
- No Kafka, outbox publisher, consumers, frontend, risk rules, archive, reconciliation, dbt, or CI yet.
- Budget alert email verification unconfirmed.
- Refunds and payment attempts tables exist but nothing writes to them yet.

## Update: Phase 3 (Kafka pipeline) — supersedes any "no Kafka/consumers" lines above

Verified with recorded output (tests/results/):
- API -> outbox -> outbox publisher -> Kafka topic `payment-events` -> payment-state consumer -> `projection` schema (traced for several payments).
- Publisher crash window: crash after publish, before marking published, produces 2 Kafka copies of one event_id (phase3_crash_window.txt).
- Consumer: replay from earliest gives duplicate-skipped, no changed totals; restart recovery; malformed record goes to dead_letters and later good records still process; event_history is append-only (UPDATE/DELETE rejected); read model rebuilt from history with identical totals; consumer lag 0 (phase3_consumer_checks.txt).

Not verified / not done:
- No automated pytest suite yet; checks are shell scripts.
- Risk consumer, S3 archive consumer, frontend, reconciliation, dbt, CI: not started.
- Single Kafka broker, not highly available.
- Delivery is at-least-once; no end-to-end exactly-once claim.

## Update: Phase 4 (frontend)
Verified in a browser (tests/results/phase4_manual_checks.txt): payment list, detail with event history, operational totals, synthetic-data label, last-refreshed time, bounded polling, honest error banner when the API is down, recovery after restart.
Reads go only through FastAPI (/payments, /payments/{id}, /summary), which read projection tables. Port 8080 is bound to 127.0.0.1 on the server.
Not verified / not done: no automated frontend tests, no npm lockfile committed, status shown is always PENDING because only payment.created exists so far.

## Update: Phase 5a (advisory risk rules) — verified; archive consumer NOT started
Verified (tests/results/phase5_risk_checks.txt; the earlier failing run is kept in phase5_risk_checks_run1_order_dependent.txt):
- Separate consumer group `risk-processor`; rules R1_HIGH_AMOUNT v1, R2_MERCHANT_BURST v1, R3_REPEAT_AMOUNT v1; each evaluation stores rule version, reason and the evaluated event.
- Known fixtures trigger the expected flags. Risk processing did not change payment or read-model state (checksums equal). Risk and payment-state consumers run independently (risk stopped, payments still project; risk catches up). Replay from the start adds no duplicate evaluations. Offsets are committed only after the DB transaction commits. Consumer lag 0.
Not verified / not done: risk views in the frontend; S3 archive consumer; automated (pytest) tests; behaviour under high volume.
Flags are advisory signals, not proven fraud detection.

## Update: Phase 5b (raw S3 archive) — verified; frontend risk views NOT done
Verified (tests/results/phase5_archive_checks.txt): independent consumer group `archive-consumer` writes batches to s3://<private bucket>/archive/payment-events/partition=P/first-<offset>.jsonl; each record keeps topic, partition, offset, key, event_id header and the raw value (base64). Read back from S3: no gaps per partition and coverage up to Kafka's log end. With the first 2 S3 writes forced to fail (test hook), the consumer retried from the first offset and lost nothing; offsets were committed only after each successful write. Access is via the EC2 instance role; no keys exist anywhere.
Not verified / not done: crash exactly between S3 write and offset commit (would leave an overlapping object; verify.py counts these); archive of other topics; lifecycle/retention rules on the bucket; risk views in the frontend (Phase 5 item still open).

## Update: Phase 5 complete (risk views added)
Risk flags page and per-payment risk section verified in a browser (tests/results/phase5_risk_views_manual_checks.txt). Read-only endpoints: /risk/summary, /risk/flags, /risk/payments/{id}. All labelled advisory, not proof of fraud.
Not verified / not done: error banner on the risk page; automated tests; no pagination beyond latest 50.

## Update: Phase 6 prerequisites (simulated outcomes + movements ledger) — reconciliation itself NOT started
Verified (tests/results/phase6_outcomes_check.txt, phase6_consumer_checks.txt):
- API: POST /payments/{id}/capture, /fail, /refund (idempotency key required; replay returns the same result, same key with a different request is 409; over-refund, wrong-state and unknown-payment rejected). State and outbox event commit together.
- Payment-state consumer now handles payment.created/captured/failed/refunded; read model status and refunded_cents update; append-only projection.movements ledger (CAPTURE/REFUND, one row per event). Ledger totals equal app.payments/app.refunds totals. Replay adds nothing; read model rebuilds identically from history; ledger and history reject UPDATE/DELETE.
Not done: settlement file generator, S3 settlement prefix, reconciliation worker, exceptions/audit tables, reconciliation pages; frontend does not yet show captures/refunds (only status text); no automated unit tests.

## Phase 6 (backend part) — 2026-10-30
Implemented and verified (evidence in tests/results/phase6_recon_*.txt, phase6_resolution_checks.txt):
- recon schema (migration 007): settlement files (content-hash identity), raw lines, runs, matches, exceptions, append-only exception audit events.
- Synthetic settlement CSVs generated from the movements ledger (one correct file, one deliberately faulty file) and uploaded to the private S3 settlement/ prefix using the instance role.
- One-shot reconciliation worker (container): correct file -> 4/4 matched, 0 exceptions; faulty file -> 4 matched plus 1 missing, 1 duplicate, 1 amount mismatch, 1 unexpected, 1 invalid line.
- Reprocessing both files created 0 new lines/matches/exceptions/audit events (only new run records).
- API: /recon/summary, /recon/runs, /recon/exceptions, /recon/exceptions/{id}, POST .../resolve. Resolving appended a RESOLVED event; the original exception row fingerprint was unchanged; double-resolve gave 409; direct UPDATE/DELETE blocked by triggers.
Not verified / not done:
- React reconciliation and exception pages (not built yet).
- Reconciliation is run manually; nothing triggers it on S3 upload.
- Files that arrive before their movements are projected would report MISSING_SETTLEMENT; no automatic re-check.
- Resolve has no authentication; the actor is the fixed string "operator" (synthetic demo only).
- No reopen endpoint (schema allows REOPENED events).

## Phase 6 (frontend part) — 2026-10-30
- React pages #recon (summary + runs) and #exceptions (filter, detail, audit history, resolve with required note) built in frontend/src/Recon.tsx; same bounded polling (5 s, 120 polls), synthetic-data label and error banner pattern as other pages. Docker build (including TypeScript compile) passed.
- Verified: pages render real data through FastAPI; a resolve done in the browser moved counts from 4 open/1 resolved to 3 open/2 resolved (tests/phase6_frontend_manual_checks.txt).
- Not verified: no automated frontend tests; error banner on these pages not exercised with the API down.

## Phase 7 (in progress) — 2026-10-30
Implemented and verified (tests/results/phase7_*.txt):
- analytics/METRICS.md defines 8 metrics (grain, numerator/denominator, time basis, exclusions, source).
- dbt project (dbt-core 1.8.8 + dbt-postgres 1.8.2, on-demand container, schema `reporting`): 8 staging views, 5 fact tables + dim_merchant.
- `dbt run` succeeded; fixture merchants reproduce expected totals (OK 39000/2500/36500, match rate 1.0000; BAD 26500/1000/25500, match rate 0.6667).
- `dbt test`: 29 of 29 passed (keys, accepted values, ledger totals, attempts vs events, fixture totals, rate ranges, no duplicate event ids, no "revenue" labels).
- Reporting API (/reports/*) reads only the reporting schema; returns 503 if tables are not built.
Not verified / not done:
- React historical report page (not built yet).
- Duplicate-event inflation was not tested by injecting a duplicate: event_history has a primary key on event_id so one cannot be stored; staging also de-duplicates and a test flags source duplicates.
- Reporting tables are rebuilt manually with dbt and can lag live data; the git warning in `dbt debug` is harmless (no packages used).
- Known item for the Phase 8 secrets review: some committed compose files contain the local development database password; move to .env before release.

## Phase 7 complete — 2026-11-02
- React #reports page (frontend/src/Reports.tsx) reads /reports/* through FastAPI: payment volume, attempt success rate, advisory risk flags, reconciliation match rate and settlement delay, exception snapshot. Shows when dbt last built the tables and labels amounts as payment volume (not revenue) and flags as advisory.
- Verified: page values match the dbt fixture totals (tests/phase7_reports_page_manual_checks.txt). Server restarted after a pause: data intact, consumer lag 0.
- Not verified: 503 banner path, multi-day charts, automated frontend tests. Reporting tables are refreshed only by running dbt; the page does not trigger a rebuild.

## Phase 8 (in progress) — 2026-11-02
Verified with recorded results:
- Unit tests (pytest, container python:3.12-slim): 18 passed, settlement file parser (tests/results/phase8_unit_tests.txt).
- Integration/smoke tests against the live stack: 10 passed, including a create -> capture -> Kafka -> consumer -> API end-to-end check (tests/results/phase8_integration_tests.txt).
- Bounded GitHub Actions workflow added (.github/workflows/ci.yml: unit tests, Python syntax check, frontend build; 10-minute timeouts, cancels superseded runs, no schedule). Its first run result is recorded below once seen.
Not yet done in Phase 8: structured logs and basic metrics, restart/replay/backup-restore verification, bounded workload measurement, README/diagram/screenshots/demo video, secrets review, evidence export and cloud cleanup.
Known gaps: no automated tests for the consumers, risk rules or React components (covered by earlier shell/manual checks); frontend has no lockfile.
- GitHub Actions run #1 on commit 8e355bc completed successfully in 33 s (python unit tests + syntax check, frontend build), seen on the repository's Actions page 2026-11-02.

### Resume point (2026-11-02)
Paused after Phase 8 tests + CI. Next: structured logs and basic health/lag/error metrics (first read what services log now and the outbox/dead-letter/processed-events columns), then restart/replay/backup-restore verification, bounded workload measurement, secrets review (move dev DB password out of committed compose files), README/architecture diagram/screenshots/demo video, evidence export, and stopping/removing cloud resources.

## Phase 8 observability — 2026-11-17
Implemented and verified (tests/results/phase8_ops_status.txt, phase8_lag_check.txt, phase8_integration_tests_run2.txt):
- GET /ops/status: outbox backlog and oldest unpublished age, exact per-consumer lag for payment-state and risk consumers (published events not yet recorded as processed), dead-letter counts, open exceptions, in-process API request counts, overall ok/attention flag with reasons.
- Lag metric proven to move: with only the risk consumer stopped, one new payment gave risk-processor lag 1 and payment-state-processor lag 0; after restart lag returned to 0.
- Structured JSON API logs (same shape as the consumers: ts, level, svc, msg). Bounded: only 4xx/5xx and requests slower than 500 ms; route templates only, no ids, bodies or idempotency keys.
- Integration suite re-run with the new endpoint test (result in phase8_integration_tests_run2.txt).
Not verified / known gaps:
- Archive consumer lag is not exposed by the API (no database record); it is visible only through the Kafka consumer-group tool.
- The outbox publisher still logs plain text from the Kafka client library; right after a server boot it logged a one-off database name-resolution error (Docker network not ready yet) and recovered by itself. Its startup retry behaviour was not separately tested.
- API request counters reset when the API restarts; there is no metrics server or alerting (by design: no paid monitoring).

## Phase 8 observability — 2026-11-17
Implemented and verified (tests/results/phase8_ops_status.txt, phase8_lag_check.txt, phase8_integration_tests_run2.txt):
- GET /ops/status: outbox backlog and oldest unpublished age, exact per-consumer lag for payment-state and risk consumers (published events not yet recorded as processed), dead-letter counts, open exceptions, in-process API request counts, overall ok/attention flag with reasons.
- Lag metric proven to move: with only the risk consumer stopped, one new payment gave risk-processor lag 1 and payment-state-processor lag 0; after restart lag returned to 0.
- Structured JSON API logs (same shape as the consumers: ts, level, svc, msg). Bounded: only 4xx/5xx and requests slower than 500 ms; route templates only, no ids, bodies or idempotency keys.
- Integration suite re-run with the new endpoint test (result in phase8_integration_tests_run2.txt).
Not verified / known gaps:
- Archive consumer lag is not exposed by the API (no database record); it is visible only through the Kafka consumer-group tool.
- The outbox publisher still logs plain text from the Kafka client library; right after a server boot it logged a one-off database name-resolution error (Docker network not ready yet) and recovered by itself. Its startup retry behaviour was not separately tested.
- API request counters reset when the API restarts; there is no metrics server or alerting (by design: no paid monitoring).

## Phase 8 backup/restore and restart — 2026-11-17
Verified (tests/results/phase8_restore_row_counts.txt, phase8_restart_persistence.txt):
- pg_dump (custom format) of the flowledger database restored with exit 0 into a scratch database; all 28 tables had identical row counts to the live database; scratch database dropped.
- Full Docker stack stop/start (same volumes): all services came back, both DB-tracked consumers at lag 0, outbox unpublished 0, and outbox published/processed counts (77/77/77) matched the pre-restart values. The payments count after restart is not in the recorded file (before: 54), so "payments intact" rests on those matching counts, not a direct after-count. The one preserved dead-letter record survived and correctly keeps /ops/status at "attention".
Not verified / limits:
- Backups are manual and stored on the same server's disk (~/backups, not in git); there is no off-server copy or scheduled backup. The long-lived copy of events is the S3 archive; Kafka retention is not relied on.
- Restore was tested into the same Postgres instance, not onto a fresh server. Server reboot (not just stack restart) was exercised earlier by the stop/start cycles between sessions.

## Phase 8 bounded workload — 2026-11-17
Measured once (tests/load/bounded_workload.py; output in tests/results/phase8_bounded_workload.txt): 200 synthetic payments, one sequential client running on the same EC2 server, single broker.
- Send phase 3.77 s (~53 payments/s). API latency p50 18.7 ms, p95 31.5 ms, max 40.3 ms.
- All 200 reached both consumers' projections: outbox empty and lag 0 for both consumers 7.9 s after the last request (includes the publisher polling interval).
- Row counts grew by exactly 200 in payments, outbox events, state-processed events and risk-processed events (54|77|77|77 -> 254|277|277|277): one event per payment, no loss or duplication observed.
Limits: one run, no repeats or confidence intervals; client on the same machine (no network latency); not a capacity or throughput claim; the 200 extra synthetic payments remain in the demo database; dbt reporting tables were not rebuilt after this run.

## Phase 8 secrets review — 2026-11-17
Checked (read-only searches of tracked files and all git history, values never printed):
- Compose files take database passwords from ${POSTGRES_PASSWORD} / ${DBT_PASSWORD}, filled from the uncommitted infrastructure/.env. The earlier note in this file saying compose files contain the development password is superseded: current files contain only placeholders.
- The real Postgres password appears in 0 tracked files and 0 commits across all branches (no tags). No AWS access key ids or private-key blocks appear anywhere in history. No .env, .pem, .key or .dump file is tracked; .gitignore excludes them.
Not covered / still open:
- Screenshots and demo video (2026-12-11 check): every sampled frame shows only localhost pages with synthetic data, no AWS console, account ids, instance ids, IPs or credentials. The video was checked from frames sampled every 10 s plus focused sections, not every frame. The owner's own visual review of the screenshots is still pending.
- The EC2 SSH key (.pem) lives on the owner's laptop outside the repo; it should be deleted or moved after the cloud resources are removed.
- The database password is a development value used only on a short-lived demo server with ports not published to the internet; it is not a production-grade secret-management setup (no secrets manager).

## Screenshots refreshed — 2026-12-11
The five files in docs/screenshots/ were replaced with frames taken from the recorded demo (docs/demo/FlowLedger_demo_captioned.mp4), with the caption bar cropped off. They show the real UI through localhost:8080 with the Dec 11 data: 572 payments (548 PENDING, 23 captured, 1 failed), the Dec 11 reconciliation runs and exceptions (including a resolved AMOUNT_MISMATCH with its audit history), and the reports page after the dbt rebuild. Each was viewed after extraction: synthetic-data banner and localhost address only; no AWS console, IPs or credentials. The owner's own review is still pending. The section below describes the original 2026-11-17 set, which is superseded.

## Phase 8 screenshots — 2026-11-17 (superseded)
Five full-page screenshots of the React UI (payments, risk, reconciliation, exceptions, reports) are in docs/screenshots/, captured with a headless Chromium (Playwright 1.49.0, temporary container, image removed afterwards) against the running stack through localhost:8080. Page text of the reconciliation, exceptions and risk pages was reviewed beforehand for non-synthetic content (none: synthetic banner, truncated merchant ids, payment ids, amounts; no bucket names, IPs or account ids).
Not done: the owner has not yet visually reviewed each PNG; the demo video is not recorded yet.

## Resume point — 2026-11-17 (paused)
Phase 8 done: tests + CI, ops status, lag check, backup/restore, restart persistence, bounded workload, dbt rebuild (43/43), secrets review, final README + diagram, screenshots.
Phase 8 remaining:
- Owner visually reviews docs/screenshots/*.png on GitHub (not yet done).
- Demo video (choice pending: live screen recording of the UI while payments are created, or captioned slideshow from the screenshots).
- Final claims check of README/PROJECT_STATUS against tests/results.
- Export evidence (repo is on GitHub; keep screenshots, results and video), then stop or remove cloud resources (EC2, EBS, S3 bucket, instance role) and check remaining credits/consumption.
- Housekeeping: delete the EC2 .pem from the laptop after teardown; confirm the AWS Budgets alert email.
Practical notes: web UI is published on the server at 127.0.0.1:8080 (forward port 8080 in VS Code Ports; API on 8000); run dbt with `docker compose run --rm dbt build` from infrastructure/; the EC2 public IP changes on every start (update the SSH config HostName).

## Demo video (2026-12-11)
- Screen recording of the UI, 4 min 35 s, with text captions. The video file is not stored in git (see README for where it lives).
- `tests/load/demo_traffic.py` creates 50 synthetic payments, one every 1.5 s, so the live totals visibly climb. It is a demo helper, not a performance test.
- On camera: payments page updating, risk flags, reconciliation runs, exceptions list, two exceptions resolved with notes (audit history shows DETECTED then RESOLVED), then a dbt rebuild updating the Reports snapshot.
- Limits: the demo payments stay PENDING (no outcomes simulated). The Reports exception table lags live data until dbt runs, by design. The recording was edited only to add captions and crop empty page space; no content was altered.

## Final claims check — 2026-12-11
Compared README and this file against tests/results and live checks:
- Matches evidence: 18 unit tests, 11 integration tests, dbt 43/43 (6 tables, 8 views, 29 tests), 28-table restore counts, bounded-workload figures, earlier (2026-11-17) screenshot showing 238 PENDING of 254 payments (superseded by the 2026-12-11 screenshots, which show 548 PENDING of 572).
- CI: the five most recent GitHub Actions runs succeeded (27-33 s), including the commits that added the demo script and video (tests/results/phase8_ci_runs.txt). This replaces the earlier "first run" wording.
- Corrected wording: workload row counts (only four tables were counted, not "every table"); restart evidence (counts matched, no direct payments after-count); fixture settlement days (two, not one).
- Demo reconciliation (2026-12-11, transcribed from the terminal, tests/results/phase8_demo_recon_run.txt): faulty file gave matched 4, missing 1, duplicates 1, amount mismatches 1, unexpected 1, invalid 1 (5 new exceptions); clean file matched 4 with 0 exceptions.
- Still not covered by automated tests: consumer internals, risk rules, React components. The archive consumer's lag is visible only through Kafka tooling.
