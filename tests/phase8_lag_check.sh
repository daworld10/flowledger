#!/usr/bin/env bash
# Phase 8: shows the lag metric moves when one consumer is stopped, and recovers after restart. Synthetic data only.
set -u
cd "$(dirname "$0")/../infrastructure"
lag() { curl -s localhost:8000/ops/status | python3 -c 'import sys,json;d=json.load(sys.stdin);print({c["consumer"]:c["lag_events"] for c in d["consumers"]}, "| outbox unpublished", d["outbox"]["unpublished"])'; }
echo "== 1. baseline (expect all lag 0)"; lag
docker compose stop risk-consumer >/dev/null 2>&1; echo "-- risk-consumer stopped"
curl -s -o /dev/null -X POST localhost:8000/payments -H "Idempotency-Key: lag-check-$(date +%s)" -H "Content-Type: application/json" \
  -d '{"merchant_id":"00000000-0000-4000-8000-000000000001","amount_cents":3333,"currency":"USD"}'
sleep 8
echo "== 2. one payment created while risk-consumer is down (expect risk-processor lag 1, payment-state-processor lag 0)"; lag
docker compose start risk-consumer >/dev/null 2>&1; echo "-- risk-consumer started"
for i in $(seq 1 20); do
  l=$(curl -s localhost:8000/ops/status | python3 -c 'import sys,json;d=json.load(sys.stdin);print(sum(c["lag_events"] for c in d["consumers"]))')
  [ "$l" = "0" ] && break; sleep 2
done
echo "== 3. after restart (expect all lag 0 within 40 s)"; lag
