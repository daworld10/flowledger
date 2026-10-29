#!/usr/bin/env bash
set -u
cd "$(dirname "$0")/../infrastructure"
PSQL="docker compose exec -T postgres psql -U flowledger -d flowledger -At"
M=00000000-0000-4000-8000-000000000001
echo "== 1 stop the normal publisher first"
docker compose stop outbox-publisher > /dev/null 2>&1
echo "== 2 create payment (amount 3333) while no publisher runs"
curl -s -X POST localhost:8000/payments -H 'Content-Type: application/json' -H "Idempotency-Key: crash-demo-$(date +%s)" -d "{\"merchant_id\":\"$M\",\"amount_cents\":3333,\"currency\":\"USD\"}"; echo
EID=$($PSQL -c "select id from app.outbox_events where (payload->>'amount_cents')::int = 3333 order by created_at desc limit 1")
echo "event_id under test: $EID"
echo "== 3 run one crashing publisher (publishes to Kafka, exits before marking the row)"
timeout 60 docker compose run --rm -T -e CRASH_AFTER_PUBLISH=1 outbox-publisher 2>&1 | grep -E 'CRASH_AFTER|published'
echo "crashing publisher exit code: ${PIPESTATUS[0]}"
echo "== 4 row after crash (expect published=f)"
$PSQL -c "select id, published_at is not null as published from app.outbox_events where id = '$EID'"
echo "== 5 start normal publisher (expect it to republish, then published=t)"
docker compose up -d outbox-publisher > /dev/null 2>&1
sleep 12
$PSQL -c "select id, published_at is not null as published from app.outbox_events where id = '$EID'"
echo "== 6 Kafka messages carrying this event_id (expect 2 = duplicate delivery)"
docker compose exec -T kafka /opt/kafka/bin/kafka-console-consumer.sh --bootstrap-server localhost:9092 --topic payment-events --from-beginning --timeout-ms 15000 --property print.headers=true 2>/dev/null | grep -c "event_id:$EID"
