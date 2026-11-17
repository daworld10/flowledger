import hashlib
import json
import os
from uuid import UUID

import psycopg
from fastapi import FastAPI, Header, HTTPException, Response
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field

DATABASE_URL = os.environ["DATABASE_URL"]
app = FastAPI(title="FlowLedger payments (synthetic data only)")


class PaymentIn(BaseModel):
    merchant_id: UUID
    amount_cents: int = Field(gt=0, le=100_000_000)
    currency: str = Field(default="USD", pattern="^USD$")


def to_json(p):
    return {
        "id": str(p["id"]),
        "merchant_id": str(p["merchant_id"]),
        "amount_cents": p["amount_cents"],
        "currency": p["currency"],
        "status": p["status"],
        "created_at": p["created_at"].isoformat(),
    }


@app.get("/health")
def health():
    with psycopg.connect(DATABASE_URL) as conn:
        conn.execute("select 1")
    return {"status": "ok"}


@app.post("/payments", status_code=201)
def create_payment(
    body: PaymentIn,
    response: Response,
    idempotency_key: str = Header(min_length=1, max_length=200),
):
    request_hash = hashlib.sha256(
        json.dumps(body.model_dump(mode="json"), sort_keys=True).encode()
    ).hexdigest()
    with psycopg.connect(DATABASE_URL, row_factory=dict_row) as conn:
        with conn.transaction():
            if not conn.execute(
                "select 1 from app.merchants where id = %s", (body.merchant_id,)
            ).fetchone():
                raise HTTPException(404, "unknown merchant")
            claimed = conn.execute(
                "insert into app.idempotency_keys (merchant_id, idempotency_key, request_hash) "
                "values (%s, %s, %s) on conflict do nothing returning idempotency_key",
                (body.merchant_id, idempotency_key, request_hash),
            ).fetchone()
            if not claimed:
                row = conn.execute(
                    "select request_hash, payment_id from app.idempotency_keys "
                    "where merchant_id = %s and idempotency_key = %s",
                    (body.merchant_id, idempotency_key),
                ).fetchone()
                if row["request_hash"] != request_hash:
                    raise HTTPException(409, "idempotency key reused with a different request")
                if row["payment_id"] is None:
                    raise HTTPException(409, "original request still in progress")
                existing = conn.execute(
                    "select * from app.payments where id = %s", (row["payment_id"],)
                ).fetchone()
                response.status_code = 200
                return to_json(existing)
            payment = conn.execute(
                "insert into app.payments (merchant_id, amount_cents, currency, status) "
                "values (%s, %s, %s, 'PENDING') returning *",
                (body.merchant_id, body.amount_cents, body.currency),
            ).fetchone()
            conn.execute(
                "insert into app.outbox_events (aggregate_id, event_type, payload) "
                "values (%s, 'payment.created', %s)",
                (payment["id"], Jsonb(to_json(payment))),
            )
            conn.execute(
                "update app.idempotency_keys set payment_id = %s "
                "where merchant_id = %s and idempotency_key = %s",
                (payment["id"], body.merchant_id, idempotency_key),
            )
    return to_json(payment)


# ---- Read-only operational views (Phase 4). Read consumer-built projections only. ----
from psycopg.rows import dict_row  # noqa: E402


def _iso(v):
    return v.isoformat() if v is not None else None


def _read_row(r):
    return {
        "payment_id": str(r["payment_id"]),
        "merchant_id": str(r["merchant_id"]),
        "amount_cents": r["amount_cents"],
        "currency": r["currency"],
        "status": r["status"],
        "payment_created_at": _iso(r["payment_created_at"]),
        "updated_at": _iso(r["updated_at"]),
    }


@app.get("/payments")
def list_payments(limit: int = 50):
    limit = max(1, min(limit, 200))
    with psycopg.connect(DATABASE_URL, row_factory=dict_row) as conn:
        rows = conn.execute(
            "select * from projection.payment_read_model "
            "order by payment_created_at desc, payment_id limit %s",
            (limit,),
        ).fetchall()
    return {"synthetic_data": True, "limit": limit, "payments": [_read_row(r) for r in rows]}


@app.get("/payments/{payment_id}")
def get_payment(payment_id: UUID):
    with psycopg.connect(DATABASE_URL, row_factory=dict_row) as conn:
        r = conn.execute(
            "select * from projection.payment_read_model where payment_id = %s",
            (payment_id,),
        ).fetchone()
        if r is None:
            exists = conn.execute(
                "select 1 as x from app.payments where id = %s", (payment_id,)
            ).fetchone()
            if exists:
                raise HTTPException(202, "payment exists but is not projected yet")
            raise HTTPException(404, "payment not found")
        events = conn.execute(
            "select event_id, event_type, event_created_at, received_at "
            "from projection.event_history where aggregate_id = %s order by received_at",
            (payment_id,),
        ).fetchall()
    return {
        "synthetic_data": True,
        "payment": _read_row(r),
        "events": [
            {
                "event_id": str(e["event_id"]),
                "event_type": e["event_type"],
                "event_created_at": _iso(e["event_created_at"]),
                "received_at": _iso(e["received_at"]),
            }
            for e in events
        ],
    }


@app.get("/summary")
def summary():
    with psycopg.connect(DATABASE_URL, row_factory=dict_row) as conn:
        t = conn.execute(
            "select count(*)::bigint as n, coalesce(sum(amount_cents),0)::bigint as cents, "
            "max(updated_at) as last_update from projection.payment_read_model"
        ).fetchone()
        by_status = conn.execute(
            "select status, count(*)::bigint as n, sum(amount_cents)::bigint as cents "
            "from projection.payment_read_model group by status order by status"
        ).fetchall()
        authoritative = conn.execute("select count(*)::bigint as n from app.payments").fetchone()
        unpublished = conn.execute(
            "select count(*)::bigint as n from app.outbox_events where published_at is null"
        ).fetchone()
    return {
        "synthetic_data": True,
        "currency": "USD",
        "projected_payments": t["n"],
        "projected_amount_cents": t["cents"],
        "by_status": [{"status": s["status"], "count": s["n"], "amount_cents": s["cents"]} for s in by_status],
        "last_projection_update": _iso(t["last_update"]),
        "payments_not_yet_projected": authoritative["n"] - t["n"],
        "outbox_unpublished": unpublished["n"],
    }


# ---- Read-only risk views (Phase 5). Advisory flags, not proof of fraud. ----
@app.get("/risk/summary")
def risk_summary():
    with psycopg.connect(DATABASE_URL, row_factory=dict_row) as conn:
        rules = conn.execute(
            "select rule_id, rule_version, count(*)::bigint as evaluated, "
            "(count(*) filter (where outcome = 'FLAG'))::bigint as flags "
            "from risk.current_evaluations group by 1, 2 order by 1, 2"
        ).fetchall()
        last = conn.execute("select max(evaluated_at) as t from risk.evaluations").fetchone()
        behind = conn.execute(
            "select count(*)::bigint as n from projection.payment_read_model p "
            "where not exists (select 1 from risk.payment_facts f where f.payment_id = p.payment_id)"
        ).fetchone()
    return {
        "synthetic_data": True,
        "advisory_only": True,
        "rules": [dict(r) for r in rules],
        "last_evaluation": _iso(last["t"]),
        "payments_not_yet_risk_evaluated": behind["n"],
    }


@app.get("/risk/flags")
def risk_flags(limit: int = 50):
    limit = max(1, min(limit, 200))
    with psycopg.connect(DATABASE_URL, row_factory=dict_row) as conn:
        rows = conn.execute(
            "select e.event_id, e.payment_id, e.rule_id, e.rule_version, e.revision, e.reason, "
            "e.evaluated_at, f.amount_cents, f.merchant_id "
            "from risk.current_evaluations e left join risk.payment_facts f on f.event_id = e.event_id "
            "where e.outcome = 'FLAG' order by e.evaluated_at desc, e.event_id limit %s",
            (limit,),
        ).fetchall()
    return {
        "synthetic_data": True,
        "advisory_only": True,
        "flags": [
            {
                "event_id": str(r["event_id"]),
                "payment_id": str(r["payment_id"]),
                "rule_id": r["rule_id"],
                "rule_version": r["rule_version"],
                "revision": r["revision"],
                "reason": r["reason"],
                "evaluated_at": _iso(r["evaluated_at"]),
                "amount_cents": r["amount_cents"],
                "merchant_id": str(r["merchant_id"]) if r["merchant_id"] else None,
            }
            for r in rows
        ],
    }


@app.get("/risk/payments/{payment_id}")
def risk_for_payment(payment_id: UUID):
    with psycopg.connect(DATABASE_URL, row_factory=dict_row) as conn:
        rows = conn.execute(
            "select rule_id, rule_version, outcome, reason, revision, evaluated_at "
            "from risk.current_evaluations where payment_id = %s order by rule_id",
            (payment_id,),
        ).fetchall()
    return {
        "synthetic_data": True,
        "advisory_only": True,
        "evaluations": [
            {
                "rule_id": r["rule_id"],
                "rule_version": r["rule_version"],
                "outcome": r["outcome"],
                "reason": r["reason"],
                "revision": r["revision"],
                "evaluated_at": _iso(r["evaluated_at"]),
            }
            for r in rows
        ],
    }


# ---- Simulated payment outcomes (Phase 6 prerequisite). Synthetic: no real money moves. ----
import hashlib  # noqa: E402
from uuid import uuid5  # noqa: E402

OUTCOME_NS = UUID("6f1c0a52-3d7e-4b8a-9c11-2f5e8a4d7b30")


def _lock_payment(conn, payment_id):
    p = conn.execute("select * from app.payments where id = %s for update", (payment_id,)).fetchone()
    if p is None:
        raise HTTPException(404, "payment not found")
    return p


def _claim(conn, merchant_id, key, payment_id, request_hash):
    """True if this is the first use of the key; False for a same-request replay."""
    row = conn.execute(
        "insert into app.idempotency_keys (merchant_id, idempotency_key, request_hash, payment_id) "
        "values (%s, %s, %s, %s) on conflict do nothing returning idempotency_key",
        (merchant_id, key, request_hash, payment_id),
    ).fetchone()
    if row is not None:
        return True
    existing = conn.execute(
        "select request_hash from app.idempotency_keys where merchant_id = %s and idempotency_key = %s",
        (merchant_id, key),
    ).fetchone()
    if existing["request_hash"] != request_hash:
        raise HTTPException(409, "idempotency key reused with a different request")
    return False


def _emit(conn, payment_id, event_type, payload):
    conn.execute(
        "insert into app.outbox_events (aggregate_id, event_type, payload) values (%s, %s, %s)",
        (payment_id, event_type, Jsonb(payload)),
    )


def _attempt(conn, payment_id, status, reason=None):
    n = conn.execute(
        "select coalesce(max(attempt_number), 0) + 1 as n from app.payment_attempts where payment_id = %s",
        (payment_id,),
    ).fetchone()["n"]
    conn.execute(
        "insert into app.payment_attempts (payment_id, attempt_number, status, failure_reason) "
        "values (%s, %s, %s, %s)",
        (payment_id, n, status, reason),
    )
    return n


def _outcome(payment_id, key, op, new_status, event_type, attempt_status, reason):
    h = hashlib.sha256(f"{op}:{payment_id}".encode()).hexdigest()
    with psycopg.connect(DATABASE_URL, row_factory=dict_row) as conn:
        with conn.transaction():
            p = _lock_payment(conn, payment_id)
            if not _claim(conn, p["merchant_id"], key, payment_id, h):
                return {"replayed": True, "payment": to_json(p)}
            if p["status"] not in ("PENDING", "AUTHORIZED"):
                raise HTTPException(409, f"payment is {p['status']}; cannot {op}")
            n = _attempt(conn, payment_id, attempt_status, reason)
            p = conn.execute(
                "update app.payments set status = %s where id = %s returning *", (new_status, payment_id)
            ).fetchone()
            now = conn.execute("select now() as t").fetchone()["t"]
            _emit(conn, payment_id, event_type, {
                "payment_id": str(payment_id), "merchant_id": str(p["merchant_id"]),
                "amount_cents": p["amount_cents"], "currency": p["currency"],
                "status": new_status, "attempt_number": n, "occurred_at": now.isoformat(),
            })
            return {"replayed": False, "payment": to_json(p)}


@app.post("/payments/{payment_id}/capture")
def capture_payment(payment_id: UUID, idempotency_key: str = Header(min_length=1, max_length=200)):
    return _outcome(payment_id, idempotency_key, "capture", "CAPTURED", "payment.captured", "SUCCEEDED", None)


@app.post("/payments/{payment_id}/fail")
def fail_payment(payment_id: UUID, idempotency_key: str = Header(min_length=1, max_length=200)):
    return _outcome(payment_id, idempotency_key, "fail", "FAILED", "payment.failed", "FAILED", "simulated_decline")


class RefundIn(BaseModel):
    amount_cents: int = Field(gt=0, le=100_000_000)


@app.post("/payments/{payment_id}/refund")
def refund_payment(payment_id: UUID, body: RefundIn, idempotency_key: str = Header(min_length=1, max_length=200)):
    h = hashlib.sha256(f"refund:{payment_id}:{body.amount_cents}".encode()).hexdigest()
    with psycopg.connect(DATABASE_URL, row_factory=dict_row) as conn:
        with conn.transaction():
            p = _lock_payment(conn, payment_id)
            refund_id = uuid5(OUTCOME_NS, f"refund:{p['merchant_id']}:{idempotency_key}")
            if not _claim(conn, p["merchant_id"], idempotency_key, payment_id, h):
                r = conn.execute("select * from app.refunds where id = %s", (refund_id,)).fetchone()
                return {"replayed": True, "refund": {"id": str(r["id"]), "payment_id": str(r["payment_id"]),
                        "amount_cents": r["amount_cents"], "status": r["status"]}}
            if p["status"] != "CAPTURED":
                raise HTTPException(409, f"payment is {p['status']}; only CAPTURED payments can be refunded")
            done = int(conn.execute(
                "select coalesce(sum(amount_cents), 0) as s from app.refunds "
                "where payment_id = %s and status = 'COMPLETED'", (payment_id,)).fetchone()["s"])
            remaining = p["amount_cents"] - done
            if body.amount_cents > remaining:
                raise HTTPException(409, f"refund exceeds captured amount; remaining refundable {remaining} cents")
            r = conn.execute(
                "insert into app.refunds (id, payment_id, amount_cents, status) "
                "values (%s, %s, %s, 'COMPLETED') returning *",
                (refund_id, payment_id, body.amount_cents)).fetchone()
            now = conn.execute("select now() as t").fetchone()["t"]
            _emit(conn, payment_id, "payment.refunded", {
                "refund_id": str(refund_id), "payment_id": str(payment_id),
                "merchant_id": str(p["merchant_id"]), "amount_cents": body.amount_cents,
                "currency": p["currency"], "total_refunded_cents": done + body.amount_cents,
                "occurred_at": now.isoformat(),
            })
            return {"replayed": False, "refund": {"id": str(r["id"]), "payment_id": str(payment_id),
                    "amount_cents": r["amount_cents"], "status": r["status"]}}


from app.recon_api import router as recon_router  # noqa: E402
app.include_router(recon_router)

from app.reports_api import router as reports_router  # noqa: E402
app.include_router(reports_router)

from app.ops_api import router as ops_router, ops_middleware  # noqa: E402
app.middleware("http")(ops_middleware)
app.include_router(ops_router)
