#!/usr/bin/env bash
set -u
cd "$(dirname "$0")/../infrastructure"
P="docker compose exec -T postgres psql -U flowledger -d flowledger -At"
KCG="docker compose exec -T kafka /opt/kafka/bin/kafka-consumer-groups.sh --bootstrap-server localhost:9092"
MERCH=00000000-0000-4000-8000-000000000001
RUN=$(date +%s)

create() { # amount suffix -> payment id
  curl -s -X POST localhost:8000/payments -H "Idempotency-Key: p5-$RUN-$1-$2" \
    -H "Content-Type: application/json" \
    -d "{\"merchant_id\":\"$MERCH\",\"amount_cents\":$1,\"currency\":\"USD\"}" \
    | python3 -c 'import sys,json;print(json.load(sys.stdin)["id"])'
}
wait_eval() { # payment id: wait for its 3 rule evaluations (max ~40s)
  local n=0
  until [ "$($P -c "select count(distinct rule_id) from risk.evaluations where payment_id='$1'")" = 3 ]; do
    sleep 1; n=$((n+1)); [ $n -gt 40 ] && echo "TIMEOUT waiting for evaluations of $1" && return 1
  done
}
flags_for() { $P -c "select rule_id||' v'||rule_version||' '||outcome||' :: '||reason from risk.current_evaluations where payment_id in ($1) and outcome='FLAG' order by 1"; }
state_hash() { $P -c "select md5(coalesce((select string_agg(t::text,'|' order by id) from app.payments t),'')), md5(coalesce((select string_agg(t::text,'|' order by payment_id) from projection.payment_read_model t),''))"; }

echo "== 1 R1 high amount (expect R1 FLAG for 150000 cents)"
A=$(create 150000 a); wait_eval "$A"; flags_for "'$A'"

echo "== 2 R3 repeat amount (expect an R3 FLAG on the second 7777)"
sleep 65
B1=$(create 7777 a); B2=$(create 7777 b); wait_eval "$B1"; wait_eval "$B2"; flags_for "'$B1','$B2'"

echo "== 3 R2 burst (expect an R2 FLAG; order-dependent across partitions)"
sleep 65
C1=$(create 1111 a); C2=$(create 1212 a); C3=$(create 1313 a)
wait_eval "$C1"; wait_eval "$C2"; wait_eval "$C3"; flags_for "'$C1','$C2','$C3'"

echo "== 4 independence: risk consumer stopped, payment-state consumer keeps working"
docker compose stop risk-consumer >/dev/null 2>&1
sleep 65
D=$(create 8888 a)
n=0; until [ "$($P -c "select count(*) from projection.payment_read_model where payment_id='$D'")" = 1 ]; do sleep 1; n=$((n+1)); [ $n -gt 30 ] && break; done
echo "projected while risk is down (expect 1): $($P -c "select count(*) from projection.payment_read_model where payment_id='$D'")"
echo "risk evaluations while risk is down (expect 0): $($P -c "select count(distinct rule_id) from risk.evaluations where payment_id='$D'")"
H1=$(state_hash)
docker compose start risk-consumer >/dev/null 2>&1
wait_eval "$D"
echo "risk evaluations after it catches up (expect 3): $($P -c "select count(distinct rule_id) from risk.evaluations where payment_id='$D'")"
H2=$(state_hash)
[ "$H1" = "$H2" ] && echo "payment/read-model state unchanged by risk processing: YES" || echo "payment/read-model state unchanged by risk processing: NO"

echo "== 5 replay risk group from the start (expect evaluation count unchanged)"
docker compose stop risk-consumer >/dev/null 2>&1
BEFORE=$($P -c "select (select count(*) from risk.evaluations)||'|'||count(*)||'|'||count(*) filter (where outcome='FLAG') from risk.current_evaluations")
$KCG --group risk-processor --topic payment-events --reset-offsets --to-earliest --execute 2>&1 | grep -c payment-events
docker compose start risk-consumer >/dev/null 2>&1
sleep 20
AFTER=$($P -c "select (select count(*) from risk.evaluations)||'|'||count(*)||'|'||count(*) filter (where outcome='FLAG') from risk.current_evaluations")
echo "all-rows|current|flags before: $BEFORE  after: $AFTER"
echo "duplicate-skipped log lines in last 40s: $(docker compose logs --since 40s risk-consumer | grep -c duplicate-skipped)"

echo "== 6 consumer group lag (expect LAG 0)"
$KCG --describe --group risk-processor 2>&1 | grep -v '^$'
$KCG --describe --group payment-state-processor 2>&1 | grep -v '^$'
