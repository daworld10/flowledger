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
