#!/usr/bin/env bash
set -u
cd "$(dirname "$0")/../infrastructure"
P="docker compose exec -T postgres psql -U flowledger -d flowledger -At"
KCG="docker compose exec -T kafka /opt/kafka/bin/kafka-consumer-groups.sh --bootstrap-server localhost:9092"
lag() { $KCG --describe --group payment-state-processor 2>/dev/null | awk '$2=="payment-events" && $6 ~ /^[0-9]+$/ {s+=$6; n++} END{print (n==3 ? s : "?")}'; }
wait_lag() { local i=0; until [ "$(lag)" = 0 ]; do sleep 2; i=$((i+1)); [ $i -gt 40 ] && echo "TIMEOUT waiting for lag 0" && return 1; done; }
snap() { $P -c "select (select count(*) from projection.event_history)||'|'||(select count(*) from projection.movements)||'|'||(select count(*) from projection.processed_events where consumer_name='payment-state-processor')||'|'||(select count(*) from projection.dead_letters)"; }
rmhash() { $P -c "select md5(string_agg(payment_id::text||status||amount_cents::text||refunded_cents::text, ',' order by payment_id)) from projection.payment_read_model"; }

echo "== 1 consumer catches up on the backlog of new event types"
wait_lag; echo "lag now: $(lag)"
echo "history|movements|processed|dead_letters: $(snap)"
echo "== 2 read model for the two payments from the outcomes test (expect 30000 FAILED refunded=0 and 20000 CAPTURED refunded=20000)"
$P -c "select amount_cents||' '||status||' refunded='||refunded_cents from projection.payment_read_model where amount_cents in (20000,30000) order by payment_created_at desc limit 2"
echo "== 3 movements ledger (expect CAPTURE|1|20000 and REFUND|2|20000)"
$P -c "select movement_type, count(*), sum(amount_cents) from projection.movements group by movement_type order by movement_type"
echo "== 4 ledger vs authoritative app tables (each pair should be equal)"
echo "captured: ledger $($P -c "select coalesce(sum(amount_cents),0) from projection.movements where movement_type='CAPTURE'") vs app $($P -c "select coalesce(sum(amount_cents),0) from app.payments where status='CAPTURED'")"
echo "refunded: ledger $($P -c "select coalesce(sum(amount_cents),0) from projection.movements where movement_type='REFUND'") vs app $($P -c "select coalesce(sum(amount_cents),0) from app.refunds where status='COMPLETED'")"
echo "== 5 replay from the start (expect counts unchanged)"
docker compose stop payment-state-consumer >/dev/null 2>&1
B=$(snap)
$KCG --group payment-state-processor --topic payment-events --reset-offsets --to-earliest --execute 2>&1 | grep -c payment-events
docker compose start payment-state-consumer >/dev/null 2>&1
sleep 6; wait_lag; sleep 4
echo "before: $B   after: $(snap)"
echo "duplicate-skipped log lines in last 90s: $(docker compose logs --since 90s payment-state-consumer | grep -c duplicate-skipped)"
echo "== 6 rebuild read model from history (expect same hash) and backfill (expect 0)"
H1=$(rmhash); echo "rebuilt rows: $($P -c "select projection.rebuild_payment_read_model()")"; H2=$(rmhash)
[ "$H1" = "$H2" ] && echo "read model identical after rebuild: YES" || echo "read model identical after rebuild: NO"
echo "backfill_movements inserted: $($P -c "select projection.backfill_movements()")"
echo "== 7 ledger and history are append-only (expect two 'append-only' errors each)"
$P -c "update projection.movements set amount_cents = 1" 2>&1 | grep -o "movements is append-only"
$P -c "delete from projection.movements" 2>&1 | grep -o "movements is append-only"
$P -c "update projection.event_history set event_type = 'x'" 2>&1 | grep -o "event_history is append-only"
echo "== 8 lag (expect 0)"; echo "payment-state-processor lag: $(lag)"
