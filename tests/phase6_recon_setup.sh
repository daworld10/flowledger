#!/usr/bin/env bash
# Creates two synthetic merchants with known captures/refunds through the real API. Synthetic data only.
set -u
cd "$(dirname "$0")/../infrastructure"
P="docker compose exec -T postgres psql -U flowledger -d flowledger -At"
RUN=$(date +%s)
newid() { python3 -c 'import uuid;print(uuid.uuid4())'; }
OK=$(newid); BAD=$(newid)
$P -c "insert into app.merchants (id, name) values ('$OK','Recon Test OK $RUN'),('$BAD','Recon Test BAD $RUN')"
pay() { # merchant amount -> prints payment id after creating and capturing it
  local id
  id=$(curl -s -X POST localhost:8000/payments -H "Idempotency-Key: rs-$RUN-$1-$2" -H "Content-Type: application/json" \
        -d "{\"merchant_id\":\"$1\",\"amount_cents\":$2,\"currency\":\"USD\"}" | python3 -c 'import sys,json;print(json.load(sys.stdin)["id"])')
  curl -s -o /dev/null -X POST "localhost:8000/payments/$id/capture" -H "Idempotency-Key: rsc-$RUN-$id"
  echo "$id"
}
refund() { curl -s -o /dev/null -X POST "localhost:8000/payments/$1/refund" -H "Idempotency-Key: rsr-$RUN-$1" \
            -H "Content-Type: application/json" -d "{\"amount_cents\":$2}"; }

a1=$(pay $OK 10000); a2=$(pay $OK 25000); a3=$(pay $OK 4000); refund "$a1" 2500
b1=$(pay $BAD 5100); b2=$(pay $BAD 5200); b3=$(pay $BAD 5300); b4=$(pay $BAD 5400); b5=$(pay $BAD 5500); refund "$b5" 1000
printf 'OK=%s\nBAD=%s\n' "$OK" "$BAD" > /tmp/phase6_recon_state.env
echo "merchant OK:  $OK"
echo "merchant BAD: $BAD"
echo "waiting for the ledger (expect 10 movements)..."
n=0
until [ "$($P -c "select count(*) from projection.movements where merchant_id in ('$OK','$BAD')")" = 10 ]; do
  sleep 2; n=$((n+1)); [ $n -gt 30 ] && echo "TIMEOUT: ledger not complete" && break
done
echo "ledger (expect BAD|CAPTURE|5|26500, BAD|REFUND|1|1000, OK|CAPTURE|3|39000, OK|REFUND|1|2500):"
$P -c "select case merchant_id when '$OK' then 'OK' else 'BAD' end, movement_type, count(*), sum(amount_cents) from projection.movements where merchant_id in ('$OK','$BAD') group by 1,2 order by 1,2"
echo "all movements dated (UTC): $($P -c "select string_agg(distinct (occurred_at at time zone 'UTC')::date::text, ',') from projection.movements where merchant_id in ('$OK','$BAD')")"
