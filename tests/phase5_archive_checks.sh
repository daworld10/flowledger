#!/usr/bin/env bash
set -u
cd "$(dirname "$0")/../infrastructure"
KCG="docker compose exec -T kafka /opt/kafka/bin/kafka-consumer-groups.sh --bootstrap-server localhost:9092"
MERCH=00000000-0000-4000-8000-000000000001
RUN=$(date +%s)
create() {
  curl -s -o /dev/null -X POST localhost:8000/payments -H "Idempotency-Key: p5a-$RUN-$1" \
    -H "Content-Type: application/json" \
    -d "{\"merchant_id\":\"$MERCH\",\"amount_cents\":$1,\"currency\":\"USD\"}"
}
ends() { $KCG --describe --group archive-consumer 2>/dev/null | awk '$2=="payment-events"{printf "%s:%s,",$3,$5}'; }
verify() { docker compose run --rm -T --no-deps -e EXPECTED_ENDS="$(ends)" archive-consumer python -u verify.py 2>&1 | tail -6; }

echo "== 1 baseline"
verify

echo "== 2 archive consumer stopped; 3 payments created meanwhile"
docker compose stop archive-consumer >/dev/null 2>&1
create 9001; create 9002; create 9003
sleep 5
echo "== 3 restart with the first 2 S3 writes forced to fail (test hook)"
SIMULATE_PUT_FAILURES=2 docker compose up -d archive-consumer >/dev/null 2>&1
sleep 45
echo "-- log (failures, retries, writes, commits):"
docker compose logs --since 60s archive-consumer | grep -E "failed|object written|offset committed|started" | cut -c1-230
echo "-- verify after failures:"
verify

echo "== 4 back to normal; stop, create 1 payment, restart (recovery)"
docker compose stop archive-consumer >/dev/null 2>&1
create 9004
docker compose up -d archive-consumer >/dev/null 2>&1
sleep 30
verify

echo "== 5 lineage sample (newest object, first line, value truncated)"
docker compose run --rm -T --no-deps archive-consumer python -c "
import boto3,json,os
b=os.environ['ARCHIVE_BUCKET'];s=boto3.client('s3')
objs=[o for p in s.get_paginator('list_objects_v2').paginate(Bucket=b,Prefix='archive/payment-events/') for o in p.get('Contents',[])]
o=max(objs,key=lambda x:x['LastModified'])
r=json.loads(s.get_object(Bucket=b,Key=o['Key'])['Body'].read().decode().splitlines()[0])
r['value_b64']=r['value_b64'][:20]+'...'; r['value_text']=(r['value_text'] or '')[:60]+'...'
print(o['Key']); print(json.dumps(r,indent=1))
" 2>&1 | tail -16

echo "== 6 consumer group lag (expect LAG 0 for all three groups)"
for g in archive-consumer risk-processor payment-state-processor; do $KCG --describe --group $g 2>&1 | awk -v g=$g '$2=="payment-events"{print g, "partition", $3, "lag", $6}'; done
