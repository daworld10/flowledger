#!/usr/bin/env bash
# Phase 6 prerequisite: simulated capture / fail / refund endpoints. Synthetic data only.
set -u
cd "$(dirname "$0")/../infrastructure"
P="docker compose exec -T postgres psql -U flowledger -d flowledger -At"
MERCH=00000000-0000-4000-8000-000000000001
RUN=$(date +%s)
echo "(payment-state consumer stopped for this test so it does not see event types it does not know yet)"
docker compose stop payment-state-consumer >/dev/null 2>&1

create() {
  curl -s -X POST localhost:8000/payments -H "Idempotency-Key: p6-$RUN-$1" -H "Content-Type: application/json" \
    -d "{\"merchant_id\":\"$MERCH\",\"amount_cents\":$1,\"currency\":\"USD\"}" \
    | python3 -c 'import sys,json;print(json.load(sys.stdin)["id"])'
}
req() { # path key [json body]
  local body="${3:-}"; [ -z "$body" ] && body='{}'
  curl -s -w "\n%{http_code}" -X POST "localhost:8000$1" -H "Idempotency-Key: $2" \
    -H "Content-Type: application/json" -d "$body" | python3 -c '
import sys,json
t=sys.stdin.read().rsplit("\n",1); b=json.loads(t[0])
print("HTTP", t[1], "| replayed:", b.get("replayed"), "| status:", (b.get("payment") or {}).get("status"),
      "| refund:", (b.get("refund") or {}).get("amount_cents"), "| detail:", b.get("detail"))'
}

A=$(create 20000)
echo "== capture (expect 200, replayed False, CAPTURED)";            req /payments/$A/capture cap-$RUN-1
echo "== same key again (expect 200, replayed True)";                req /payments/$A/capture cap-$RUN-1
echo "== capture again with a new key (expect 409 cannot capture)";  req /payments/$A/capture cap-$RUN-2
echo "== refund 5000 (expect 200, refund 5000)";                     req /payments/$A/refund r-$RUN-1 '{"amount_cents":5000}'
echo "== same refund key again (expect 200, replayed True)";         req /payments/$A/refund r-$RUN-1 '{"amount_cents":5000}'
echo "== same key, different amount (expect 409 key reused)";       req /payments/$A/refund r-$RUN-1 '{"amount_cents":7000}'
echo "== refund 20000 (expect 409, remaining 15000)";                req /payments/$A/refund r-$RUN-2 '{"amount_cents":20000}'
echo "== refund 15000 (expect 200)";                                 req /payments/$A/refund r-$RUN-3 '{"amount_cents":15000}'
echo "== refund 1 more (expect 409, remaining 0)";                   req /payments/$A/refund r-$RUN-4 '{"amount_cents":1}'
F=$(create 30000)
echo "== fail a pending payment (expect 200, FAILED)";               req /payments/$F/fail fail-$RUN-1
echo "== capture the failed payment (expect 409)";                   req /payments/$F/capture cap-$RUN-3
echo "== refund the failed payment (expect 409 only CAPTURED)";      req /payments/$F/refund r-$RUN-5 '{"amount_cents":100}'
echo "== unknown payment (expect 404)";                              req /payments/00000000-0000-4000-8000-0000000000ff/capture cap-$RUN-4

echo "== DB evidence for the captured+refunded payment (expect created|1, captured|1, refunded|2)"
$P -c "select event_type||'|'||count(*) from app.outbox_events where aggregate_id='$A' group by event_type order by 1"
echo "refunds count|sum (expect 2|20000): $($P -c "select count(*)||'|'||coalesce(sum(amount_cents),0) from app.refunds where payment_id='$A'")"
echo "attempts (expect 1|SUCCEEDED): $($P -c "select string_agg(attempt_number||'|'||status, ',') from app.payment_attempts where payment_id='$A'")"
echo "status (expect CAPTURED): $($P -c "select status from app.payments where id='$A'")"
echo "== DB evidence for the failed payment (expect created|1, failed|1; attempt 1|FAILED; status FAILED)"
$P -c "select event_type||'|'||count(*) from app.outbox_events where aggregate_id='$F' group by event_type order by 1"
echo "attempts: $($P -c "select string_agg(attempt_number||'|'||status, ',') from app.payment_attempts where payment_id='$F'")  status: $($P -c "select status from app.payments where id='$F'")"
echo "refunds on failed payment (expect 0): $($P -c "select count(*) from app.refunds where payment_id='$F'")"
