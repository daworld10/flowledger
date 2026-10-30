#!/usr/bin/env bash
# Phase 6 resolution/audit checks. Needs state from phase6_recon_setup.sh and phase6_recon_checks.sh. Synthetic data only.
set -u
cd "$(dirname "$0")/../infrastructure"
. /tmp/phase6_recon_state.env
P="docker compose exec -T postgres psql -U flowledger -d flowledger -At"
KBAD="settlement/settlement_${BAD}_2026-10-30.csv"
ID=$($P -c "select e.id from recon.exceptions e join recon.settlement_files f on f.id=e.file_id where f.merchant_id='$BAD' and e.exception_type='AMOUNT_MISMATCH'")
echo "exception under test: $ID"
FP1=$($P -c "select md5(e::text) from recon.exceptions e where id='$ID'")
echo "== 1. resolve with a note (expect 200; 409 if this script was already run)"
curl -s -o /dev/null -w '%{http_code}\n' -X POST localhost:8000/recon/exceptions/$ID/resolve -H 'Content-Type: application/json' -d '{"note":"Synthetic test: amount difference reviewed, settlement corrected by processor."}'
echo "== 2. original row fingerprint unchanged (expect same: yes)"
FP2=$($P -c "select md5(e::text) from recon.exceptions e where id='$ID'"); [ "$FP1" = "$FP2" ] && echo "same: yes" || echo "same: NO"
$P -c "select exception_type, expected_cents, actual_cents from recon.exceptions where id='$ID'"
echo "== 3. audit history (expect DETECTED then RESOLVED)"
$P -c "select event_type||' by '||actor from recon.exception_events where exception_id='$ID' order by id"
echo "== 4. second resolve (expect 409) and too-short note (expect 422)"
curl -s -o /dev/null -w '%{http_code}\n' -X POST localhost:8000/recon/exceptions/$ID/resolve -H 'Content-Type: application/json' -d '{"note":"again please"}'
curl -s -o /dev/null -w '%{http_code}\n' -X POST localhost:8000/recon/exceptions/$ID/resolve -H 'Content-Type: application/json' -d '{"note":"x"}'
echo "== 5. reprocess faulty file (expect new_exceptions=0, exception still RESOLVED)"
docker compose run --rm reconciler "$KBAD" 2>&1 | grep -E '^(DONE|FAILED)' | sed -E 's/.*(new_exceptions=[0-9]+)$/\1/'
curl -s localhost:8000/recon/exceptions/$ID | python3 -c 'import sys,json;d=json.load(sys.stdin);print("status:",d["exception"]["status"],"| events:",[h["event_type"] for h in d["history"]])'
echo "== 6. direct SQL change attempts (expect append-only errors)"
$P -c "update recon.exceptions set detail='tampered' where id='$ID'" 2>&1 | head -1
$P -c "delete from recon.exception_events where exception_id='$ID'" 2>&1 | head -1
echo "== 7. summary (expect open_exceptions 4, resolved_exceptions 1)"
curl -s localhost:8000/recon/summary | python3 -c 'import sys,json;d=json.load(sys.stdin);print("open",d["open_exceptions"],"resolved",d["resolved_exceptions"],"matched_cents",d["matched_cents"])'
