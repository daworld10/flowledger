#!/usr/bin/env bash
set -u
cd "$(dirname "$0")/../infrastructure"
PSQL="docker compose exec -T postgres psql -U flowledger -d flowledger -At"
M=00000000-0000-4000-8000-000000000001
COUNTS="select (select count(*) from app.payments)||'|'||(select count(*) from app.outbox_events)||'|'||(select count(*) from app.idempotency_keys)"
post() { curl -s -w ' [HTTP %{http_code}]\n' -X POST localhost:8000/payments -H 'Content-Type: application/json' -H "Idempotency-Key: $1" -d "$2"; }
$PSQL < ../database/seed/001_sample.sql > /dev/null
echo "== counts before (payments|outbox|idempotency)"; $PSQL -c "$COUNTS"
echo "== 1 create payment";             post demo-0001 "{\"merchant_id\":\"$M\",\"amount_cents\":12345,\"currency\":\"USD\"}"
echo "== 2 repeat identical request";   post demo-0001 "{\"merchant_id\":\"$M\",\"amount_cents\":12345,\"currency\":\"USD\"}"
echo "== 3 same key, different amount"; post demo-0001 "{\"merchant_id\":\"$M\",\"amount_cents\":99999,\"currency\":\"USD\"}"
echo "== 4 unknown merchant";           post demo-0002 "{\"merchant_id\":\"00000000-0000-4000-8000-0000000000ff\",\"amount_cents\":500,\"currency\":\"USD\"}"
echo "== 5 invalid amount";             post demo-0003 "{\"merchant_id\":\"$M\",\"amount_cents\":-5,\"currency\":\"USD\"}"
echo "== counts after API calls";       $PSQL -c "$COUNTS"
echo "== 6 failed transaction (expect an error, then unchanged counts)"
$PSQL -v ON_ERROR_STOP=1 <<SQL
BEGIN;
INSERT INTO app.payments (merchant_id, amount_cents, currency, status) VALUES ('$M', 777, 'USD', 'PENDING');
INSERT INTO app.outbox_events (aggregate_id, event_type, payload) VALUES (gen_random_uuid(), 'payment.created', NULL);
COMMIT;
SQL
echo "== counts after failed transaction"; $PSQL -c "$COUNTS"
echo "== outbox row"; $PSQL -c "select event_type, published_at is null as unpublished, payload->>'amount_cents' as amount from app.outbox_events"
