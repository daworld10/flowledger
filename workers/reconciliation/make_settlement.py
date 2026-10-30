"""Generate synthetic settlement CSVs from the movements ledger. Synthetic data only.
Usage: make_settlement.py OK_MERCHANT BAD_MERCHANT OUT_DIR   (run from the infrastructure dir)"""
import subprocess, sys, uuid, os

HEADER = "line_id,settlement_date,merchant_id,payment_id,refund_id,line_type,amount_cents,currency"

def ledger(merchant):
    sql = ("select movement_id, payment_id, coalesce(refund_id::text,''), movement_type, amount_cents, "
           "(occurred_at at time zone 'UTC')::date from projection.movements "
           f"where merchant_id='{merchant}' order by amount_cents desc, movement_id")
    out = subprocess.run(["docker", "compose", "exec", "-T", "postgres", "psql", "-U", "flowledger",
                          "-d", "flowledger", "-At", "-F", "|", "-c", sql],
                         capture_output=True, text=True, check=True).stdout
    return [l.split("|") for l in out.strip().splitlines()]

def line(m, merchant, r):
    mid, pid, rid, typ, amt, day = r
    return f"S-{mid[:8]},{day},{merchant},{pid},{rid},{typ},{amt},USD"

def main():
    ok, bad, outdir = sys.argv[1:4]
    os.makedirs(outdir, exist_ok=True)
    rows = ledger(ok)
    day = rows[0][5]
    with open(f"{outdir}/settlement_{ok}_{day}.csv", "w") as f:
        f.write(HEADER + "\n" + "\n".join(line(0, ok, r) for r in rows) + "\n")
    rows = ledger(bad)
    day = rows[0][5]
    out = []
    for r in rows:
        amt = int(r[4])
        if r[3] == "CAPTURE" and amt == 5100:   # missing from settlement
            continue
        if r[3] == "CAPTURE" and amt == 5300:   # amount difference
            r = r[:4] + ["5350"] + r[5:]
        out.append(line(0, bad, r))
        if r[3] == "CAPTURE" and amt == 5200:   # duplicate line (same line_id twice)
            out.append(line(0, bad, r))
    out.append(f"S-unknown1,{day},{bad},{uuid.uuid4()},,CAPTURE,7777,USD")   # unexpected line
    out.append("S-garbled,not-a-date,,,,XX,abc,usd")                          # invalid line
    with open(f"{outdir}/settlement_{bad}_{day}.csv", "w") as f:
        f.write(HEADER + "\n" + "\n".join(out) + "\n")

main()
