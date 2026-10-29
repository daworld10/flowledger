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
