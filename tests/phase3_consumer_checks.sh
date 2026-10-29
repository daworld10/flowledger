#!/usr/bin/env bash
set -u
cd "$(dirname "$0")/../infrastructure"
PSQL="docker compose exec -T postgres psql -U flowledger -d flowledger -At"
KT=/opt/kafka/bin
M=00000000-0000-4000-8000-000000000001
C="select (select count(*) from projection.event_history)||'|'||(select count(*) from projection.payment_read_model)||'|'||(select count(*) from projection.processed_events)||'|'||(select count(*) from projection.dead_letters)"
S="select coalesce(sum(amount_cents),0)||' cents / '||count(*)||' payments' from projection.payment_read_model"
newpay() { curl -s -o /dev/null -w "create $1 -> HTTP %{http_code}\n" -X POST localhost:8000/payments -H 'Content-Type: application/json' -H "Idempotency-Key: consumer-check-$1-$(date +%s)" -d "{\"merchant_id\":\"$M\",\"amount_cents\":$1,\"currency\":\"USD\"}"; }
echo "(counts below are history|read_model|processed|dead_letters)"
echo "== 0 start"; $PSQL -c "$C"
echo "== 1 immutability (expect two 'append-only' errors)"
$PSQL -c "update projection.event_history set event_type='x'" 2>&1 | head -1
$PSQL -c "delete from projection.event_history" 2>&1 | head -1
echo "== 2 replay from the start of the topic"
docker compose stop payment-state-consumer > /dev/null 2>&1; sleep 5
docker compose exec -T kafka $KT/kafka-consumer-groups.sh --bootstrap-server localhost:9092 --group payment-state-processor --topic payment-events --reset-offsets --to-earliest --execute 2>&1 | grep -E 'payment-events|Error' | head -4
docker compose up -d payment-state-consumer > /dev/null 2>&1; sleep 15
echo "duplicate-skipped lines in last 60s (expect 4):"; docker compose logs --no-log-prefix --since 60s payment-state-consumer | grep -c duplicate-skipped
echo "counts after replay (expect unchanged 3|3|3|0)"; $PSQL -c "$C"
echo "== 3 restart recovery"
docker compose stop payment-state-consumer > /dev/null 2>&1
newpay 4444; sleep 5
echo "while consumer is down (expect 3|3|3|0)"; $PSQL -c "$C"
docker compose up -d payment-state-consumer > /dev/null 2>&1; sleep 15
echo "after restart (expect 4|4|4|0)"; $PSQL -c "$C"
echo "== 4 malformed message then a good payment"
echo 'this is not json' | docker compose exec -T kafka $KT/kafka-console-producer.sh --bootstrap-server localhost:9092 --topic payment-events 2>/dev/null
sleep 8; newpay 5555; sleep 8
echo "counts (expect 5|5|5|1)"; $PSQL -c "$C"
$PSQL -c "select consumer_name, error, raw_value from projection.dead_letters"
echo "== 5 rebuild read model from history"
echo "before: $($PSQL -c "$S")"
echo "rebuilt rows: $($PSQL -c "select projection.rebuild_payment_read_model()")"
echo "after:  $($PSQL -c "$S")"
echo "== 6 consumer group lag (expect LAG 0 or -)"
docker compose exec -T kafka $KT/kafka-consumer-groups.sh --bootstrap-server localhost:9092 --describe --group payment-state-processor 2>/dev/null
