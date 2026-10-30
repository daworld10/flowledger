#!/usr/bin/env bash
# Phase 6 reconciliation checks. Needs /tmp/phase6_recon_state.env from phase6_recon_setup.sh. Synthetic data only.
set -u
cd "$(dirname "$0")/../infrastructure"
. /tmp/phase6_recon_state.env
P="docker compose exec -T postgres psql -U flowledger -d flowledger -At"
KOK="settlement/settlement_${OK}_2026-10-30.csv"; KBAD="settlement/settlement_${BAD}_2026-10-30.csv"
counts() { $P -c "select (select count(*) from recon.settlement_files where merchant_id in ('$OK','$BAD')) files,
 (select count(*) from recon.settlement_lines l join recon.settlement_files f on f.id=l.file_id where f.merchant_id in ('$OK','$BAD')) lines,
 (select count(*) from recon.runs r join recon.settlement_files f on f.id=r.file_id where f.merchant_id in ('$OK','$BAD')) runs,
 (select count(*) from recon.matches m join recon.settlement_files f on f.id=m.file_id where f.merchant_id in ('$OK','$BAD')) matches,
 (select count(*) from recon.exceptions e join recon.settlement_files f on f.id=e.file_id where f.merchant_id in ('$OK','$BAD')) exceptions,
 (select count(*) from recon.exception_events x join recon.exceptions e on e.id=x.exception_id join recon.settlement_files f on f.id=e.file_id where f.merchant_id in ('$OK','$BAD')) events"; }
echo "== 1. reconcile the faulty file (expect matched 4, missing 1, duplicates 1, amount_mismatches 1, unexpected 1, invalid 1, new_exceptions=5)"
docker compose run --rm reconciler "$KBAD" 2>&1 | grep -E '^(DONE|FAILED)'
echo "== 2. exceptions for faulty file (type|expected|actual)"
$P -c "select e.exception_type, coalesce(e.expected_cents::text,'-'), coalesce(e.actual_cents::text,'-') from recon.exceptions e join recon.settlement_files f on f.id=e.file_id where f.merchant_id='$BAD' order by 1"
echo "== 3. counts before reprocessing (files|lines|runs|matches|exceptions|events)"; counts
echo "-- reprocess BOTH files (expect new_exceptions=0 each)"
docker compose run --rm reconciler "$KBAD" "$KOK" 2>&1 | grep -E '^(DONE|FAILED)'
echo "-- counts after (expect only runs +2)"; counts
echo "== 4. matched money (expect BAD 17100, OK 41500)"
$P -c "select case f.merchant_id when '$OK' then 'OK' else 'BAD' end, sum(mv.amount_cents) from recon.matches m join recon.settlement_files f on f.id=m.file_id join projection.movements mv on mv.movement_id=m.movement_id where f.merchant_id in ('$OK','$BAD') group by 1 order by 1"
