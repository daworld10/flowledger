"""Reconciliation read/resolve endpoints. Synthetic data only. Exceptions are never modified:
resolving appends a RESOLVED event to recon.exception_events."""
import os
from uuid import UUID
import psycopg
from psycopg.rows import dict_row
from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

router = APIRouter(prefix="/recon", tags=["reconciliation"])
DSN = os.environ["DATABASE_URL"]

STATUS_SQL = ("coalesce((select case x.event_type when 'RESOLVED' then 'RESOLVED' else 'OPEN' end "
              "from recon.exception_events x where x.exception_id = e.id order by x.id desc limit 1), 'OPEN')")


def _j(row):
    out = {}
    for k, v in row.items():
        out[k] = v.isoformat() if hasattr(v, "isoformat") else (str(v) if isinstance(v, UUID) else v)
    return out


def _all(sql, params=()):
    with psycopg.connect(DSN, row_factory=dict_row) as c:
        return [_j(r) for r in c.execute(sql, params).fetchall()]


@router.get("/summary")
def summary():
    rows = _all(f"""select e.exception_type, {STATUS_SQL} as status, count(*)::int as n
                    from recon.exceptions e group by 1, 2 order by 1, 2""")
    with psycopg.connect(DSN, row_factory=dict_row) as c:
        t = c.execute("""select (select count(*) from recon.settlement_files)::int files,
                                (select count(*) from recon.runs)::int runs,
                                (select count(*) from recon.matches)::int matched_movements,
                                (select coalesce(sum(mv.amount_cents),0) from recon.matches m
                                   join projection.movements mv on mv.movement_id = m.movement_id)::bigint matched_cents""").fetchone()
    return {"synthetic": True, "currency": "USD", **_j(t), "open_exceptions": sum(r["n"] for r in rows if r["status"] == "OPEN"),
            "resolved_exceptions": sum(r["n"] for r in rows if r["status"] == "RESOLVED"), "by_type": rows}


@router.get("/runs")
def runs(limit: int = Query(50, ge=1, le=200)):
    return {"synthetic": True, "runs": _all(
        """select r.id, r.status, r.started_at, r.finished_at, r.matched, r.missing, r.duplicates, r.amount_mismatches,
                  r.unexpected, r.invalid, r.new_exceptions, r.error, f.merchant_id, f.settlement_date, f.s3_key, f.line_count
           from recon.runs r join recon.settlement_files f on f.id = r.file_id order by r.started_at desc limit %s""", (limit,))}


@router.get("/exceptions")
def exceptions(status: str = Query("open", pattern="^(open|resolved|all)$"), limit: int = Query(100, ge=1, le=500)):
    want = {"open": "OPEN", "resolved": "RESOLVED"}.get(status)
    rows = _all(f"""select * from (select e.id, e.exception_type, e.detail, e.expected_cents, e.actual_cents, e.movement_id,
                           e.detected_at, f.merchant_id, f.settlement_date, {STATUS_SQL} as status
                    from recon.exceptions e join recon.settlement_files f on f.id = e.file_id) q
                    where (%s::text is null or status = %s) order by detected_at desc, id limit %s""", (want, want, limit))
    return {"synthetic": True, "exceptions": rows}


@router.get("/exceptions/{exception_id}")
def exception_detail(exception_id: UUID):
    rows = _all(f"""select e.*, f.merchant_id, f.settlement_date, f.s3_key, {STATUS_SQL} as status
                    from recon.exceptions e join recon.settlement_files f on f.id = e.file_id where e.id = %s""", (exception_id,))
    if not rows:
        raise HTTPException(404, "exception not found")
    events = _all("select id, event_type, actor, note, created_at from recon.exception_events where exception_id = %s order by id", (exception_id,))
    return {"synthetic": True, "exception": rows[0], "history": events}


class Resolve(BaseModel):
    note: str = Field(min_length=3, max_length=500)


@router.post("/exceptions/{exception_id}/resolve")
def resolve(exception_id: UUID, body: Resolve):
    with psycopg.connect(DSN, row_factory=dict_row) as c:
        with c.transaction():
            if not c.execute("select 1 from recon.exceptions where id = %s for update", (exception_id,)).fetchone():
                raise HTTPException(404, "exception not found")
            latest = c.execute("select event_type from recon.exception_events where exception_id = %s order by id desc limit 1",
                               (exception_id,)).fetchone()
            if latest and latest["event_type"] == "RESOLVED":
                raise HTTPException(409, "exception is already resolved")
            ev = c.execute("insert into recon.exception_events (exception_id, event_type, actor, note) "
                           "values (%s, 'RESOLVED', 'operator', %s) returning id, created_at", (exception_id, body.note)).fetchone()
    return {"status": "RESOLVED", "event": _j(ev)}
