"""Settlement reconciliation worker (one-shot). Synthetic data only.
Usage: reconcile.py [s3_key ...]   (no args = every object under settlement/)
Reprocessing the same file bytes creates a new run but no new lines, matches or exceptions."""
import csv, datetime as dt, hashlib, os, re, sys, uuid
import boto3, psycopg
from psycopg.rows import dict_row

BUCKET = os.environ.get("ARCHIVE_BUCKET", "")
PREFIX = "settlement/"
DB = os.environ.get("DATABASE_URL", "")
HEADER = "line_id,settlement_date,merchant_id,payment_id,refund_id,line_type,amount_cents,currency"
FNAME = re.compile(r"^settlement_([0-9a-f-]{36})_(\d{4}-\d{2}-\d{2})\.csv$")
s3 = boto3.client("s3", region_name=os.environ.get("AWS_REGION", "us-east-2"))


def parse_lines(text, merchant, day):
    lines = text.splitlines()
    if not lines or lines[0].strip() != HEADER:
        raise ValueError("unexpected header row")
    out = []
    for n, raw in enumerate(lines, 1):
        if n == 1 or not raw.strip():
            continue
        rec = dict(line_number=n, raw_line=raw, line_id=None, payment_id=None, refund_id=None,
                   line_type=None, amount_cents=None, currency=None, parse_error=None)
        try:
            f = next(csv.reader([raw]))
            if len(f) != 8:
                raise ValueError(f"expected 8 fields, got {len(f)}")
            lid, sd, mid, pid, rid, typ, amt, cur = [x.strip() for x in f]
            if not lid:
                raise ValueError("empty line_id")
            if dt.date.fromisoformat(sd).isoformat() != day:
                raise ValueError("settlement_date differs from file date")
            if str(uuid.UUID(mid)) != merchant:
                raise ValueError("merchant_id differs from file merchant")
            if typ not in ("CAPTURE", "REFUND"):
                raise ValueError("line_type must be CAPTURE or REFUND")
            pid = str(uuid.UUID(pid))
            if typ == "REFUND":
                rid = str(uuid.UUID(rid))
            elif rid:
                raise ValueError("CAPTURE line must not carry a refund_id")
            else:
                rid = None
            amount = int(amt)
            if amount <= 0:
                raise ValueError("amount_cents must be positive")
            if cur != "USD":
                raise ValueError("currency must be USD")
            rec.update(line_id=lid, payment_id=pid, refund_id=rid, line_type=typ, amount_cents=amount, currency=cur)
        except ValueError as e:
            rec["parse_error"] = str(e)
        out.append(rec)
    return out


def reconcile(conn, file_id, merchant, day, run_id):
    lines = conn.execute("select * from recon.settlement_lines where file_id=%s order by line_number", (file_id,)).fetchall()
    moves = conn.execute(
        "select movement_id, payment_id, refund_id, movement_type, amount_cents from projection.movements "
        "where merchant_id=%s and (occurred_at at time zone 'UTC')::date=%s", (merchant, day)).fetchall()
    caps = {str(m["payment_id"]): m for m in moves if m["movement_type"] == "CAPTURE"}
    refs = {str(m["refund_id"]): m for m in moves if m["movement_type"] == "REFUND"}
    c = dict(matched=0, missing=0, duplicates=0, amount_mismatches=0, unexpected=0, invalid=0)
    excs, linked, seen = [], set(), set()
    for ln in lines:
        n = ln["line_number"]
        if ln["parse_error"]:
            c["invalid"] += 1
            excs.append((f"INVALID_LINE:{file_id}:{n}", "INVALID_LINE", ln["id"], None, None, None,
                         f"line {n}: {ln['parse_error']} | raw: {ln['raw_line'][:200]}"))
            continue
        ident = (ln["line_type"], str(ln["payment_id"]), str(ln["refund_id"] or ""))
        if ident in seen:
            c["duplicates"] += 1
            excs.append((f"DUPLICATE_LINE:{file_id}:{n}", "DUPLICATE_LINE", ln["id"], None, None, ln["amount_cents"],
                         f"line {n} repeats an earlier {ln['line_type']} line for the same payment/refund"))
            continue
        seen.add(ident)
        mv = caps.get(str(ln["payment_id"])) if ln["line_type"] == "CAPTURE" else refs.get(str(ln["refund_id"]))
        if mv is None:
            c["unexpected"] += 1
            excs.append((f"UNEXPECTED_LINE:{file_id}:{n}", "UNEXPECTED_LINE", ln["id"], None, None, ln["amount_cents"],
                         f"line {n}: no {ln['line_type']} movement for this merchant and UTC day"))
            continue
        linked.add(mv["movement_id"])
        if mv["amount_cents"] == ln["amount_cents"]:
            c["matched"] += 1
            conn.execute("insert into recon.matches (movement_id, line_id, file_id, run_id) values (%s,%s,%s,%s) "
                         "on conflict do nothing", (mv["movement_id"], ln["id"], file_id, run_id))
        else:
            c["amount_mismatches"] += 1
            excs.append((f"AMOUNT_MISMATCH:{file_id}:{n}", "AMOUNT_MISMATCH", ln["id"], mv["movement_id"],
                         mv["amount_cents"], ln["amount_cents"],
                         f"line {n}: expected {mv['amount_cents']} cents, settlement says {ln['amount_cents']}"))
    for mv in moves:
        if mv["movement_id"] not in linked:
            c["missing"] += 1
            excs.append((f"MISSING_SETTLEMENT:{file_id}:{mv['movement_id']}", "MISSING_SETTLEMENT", None, mv["movement_id"],
                         mv["amount_cents"], None, f"{mv['movement_type']} of {mv['amount_cents']} cents has no settlement line"))
    new = 0
    for key, typ, line_id, mid, exp, act, detail in excs:
        r = conn.execute(
            "insert into recon.exceptions (exception_key, exception_type, file_id, movement_id, line_id, expected_cents, "
            "actual_cents, detail, detected_run_id) values (%s,%s,%s,%s,%s,%s,%s,%s,%s) "
            "on conflict (exception_key) do nothing returning id", (key, typ, file_id, mid, line_id, exp, act, detail, run_id)).fetchone()
        if r:
            new += 1
            conn.execute("insert into recon.exception_events (exception_id, event_type, actor, note) values (%s,'DETECTED','reconciler',%s)",
                         (r["id"], f"run {run_id}"))
    conn.execute("update recon.runs set status='COMPLETED', finished_at=now(), matched=%s, missing=%s, duplicates=%s, "
                 "amount_mismatches=%s, unexpected=%s, invalid=%s, new_exceptions=%s where id=%s",
                 (c["matched"], c["missing"], c["duplicates"], c["amount_mismatches"], c["unexpected"], c["invalid"], new, run_id))
    return c, new


def process(conn, key):
    m = FNAME.match(key.rsplit("/", 1)[-1])
    if not m:
        print(f"SKIP {key}: file name does not match settlement_<merchant>_<date>.csv", flush=True)
        return
    merchant, day = m.groups()
    body = s3.get_object(Bucket=BUCKET, Key=key)["Body"].read()
    sha = hashlib.sha256(body).hexdigest()
    with conn.transaction():
        row = conn.execute("select id from recon.settlement_files where content_sha256=%s", (sha,)).fetchone()
        if row:
            file_id, status = row["id"], "known file"
        else:
            parsed = parse_lines(body.decode("utf-8"), merchant, day)
            file_id = conn.execute(
                "insert into recon.settlement_files (s3_key, content_sha256, merchant_id, settlement_date, line_count) "
                "values (%s,%s,%s,%s,%s) returning id", (key, sha, merchant, day, len(parsed))).fetchone()["id"]
            for r in parsed:
                conn.execute("insert into recon.settlement_lines (file_id, line_number, line_id, payment_id, refund_id, line_type, "
                             "amount_cents, currency, raw_line, parse_error) values (%(f)s,%(line_number)s,%(line_id)s,%(payment_id)s,"
                             "%(refund_id)s,%(line_type)s,%(amount_cents)s,%(currency)s,%(raw_line)s,%(parse_error)s)", dict(r, f=file_id))
            status = "new file"
        run_id = conn.execute("insert into recon.runs (file_id, status) values (%s,'RUNNING') returning id", (file_id,)).fetchone()["id"]
    try:
        with conn.transaction():
            c, new = reconcile(conn, file_id, merchant, day, run_id)
        print(f"DONE {key} [{status}] run={run_id} {c} new_exceptions={new}", flush=True)
    except Exception as e:
        conn.execute("update recon.runs set status='FAILED', finished_at=now(), error=%s where id=%s", (str(e)[:500], run_id))
        print(f"FAILED {key} run={run_id}: {e}", flush=True)
        raise


def main():
    keys = sys.argv[1:]
    if not keys:
        keys = [o["Key"] for p in s3.get_paginator("list_objects_v2").paginate(Bucket=BUCKET, Prefix=PREFIX)
                for o in p.get("Contents", []) if o["Key"].endswith(".csv")]
    with psycopg.connect(DB, row_factory=dict_row, autocommit=True) as conn:
        for k in keys:
            process(conn, k)


if __name__ == "__main__":
    main()
