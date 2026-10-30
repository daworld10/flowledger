"""Historical reporting endpoints: read-only views over the dbt-built `reporting` schema. Synthetic data only.
Tables are rebuilt on demand with dbt, so they can lag the live operational data."""
import os
from uuid import UUID
import psycopg
from psycopg import errors
from psycopg.rows import dict_row
from fastapi import APIRouter, HTTPException

router = APIRouter(prefix="/reports", tags=["reporting"])
DSN = os.environ["DATABASE_URL"]


def _j(row):
    out = {}
    for k, v in row.items():
        if isinstance(v, UUID):
            out[k] = str(v)
        elif hasattr(v, "isoformat"):
            out[k] = v.isoformat()
        elif v.__class__.__name__ == "Decimal":
            out[k] = float(v)
        else:
            out[k] = v
    return out


def _q(sql):
    try:
        with psycopg.connect(DSN, row_factory=dict_row) as c:
            return [_j(r) for r in c.execute(sql).fetchall()]
    except errors.UndefinedTable:
        raise HTTPException(503, "reporting tables not built yet (run dbt)")


@router.get("/meta")
def meta():
    rows = _q("select max(as_of_utc) as built_at_utc from reporting.fct_open_exceptions")
    return {"synthetic": True, "currency": "USD", "built_at_utc": rows[0]["built_at_utc"],
            "note": "Rebuilt on demand with dbt; may lag live data. Amounts are payment volume, not revenue."}


@router.get("/money")
def money():
    return {"synthetic": True, "rows": _q(
        """select f.day, f.merchant_id, d.merchant_name, f.captured_amount_cents, f.refunded_amount_cents,
                  f.net_captured_amount_cents, f.capture_count, f.refund_count
           from reporting.fct_money_daily f left join reporting.dim_merchant d using (merchant_id)
           order by f.day desc, d.merchant_name limit 200""")}


@router.get("/attempts")
def attempts():
    return {"synthetic": True, "rows": _q(
        """select f.day, f.merchant_id, d.merchant_name, f.succeeded_attempts, f.failed_attempts, f.finished_attempts,
                  f.attempt_success_rate
           from reporting.fct_attempts_daily f left join reporting.dim_merchant d using (merchant_id)
           order by f.day desc, d.merchant_name limit 200""")}


@router.get("/risk")
def risk():
    return {"synthetic": True, "advisory_only": True, "rows": _q(
        "select day, rule_id, evaluations, flag_count, flagged_payments from reporting.fct_risk_flags_daily order by day desc, rule_id limit 200")}


@router.get("/reconciliation")
def reconciliation():
    return {"synthetic": True, "rows": _q(
        """select f.day, f.merchant_id, d.merchant_name, f.expected_movements, f.matched_movements, f.reconciliation_match_rate,
                  f.avg_settlement_delay_seconds, f.max_settlement_delay_seconds
           from reporting.fct_reconciliation_daily f left join reporting.dim_merchant d using (merchant_id)
           order by f.day desc, d.merchant_name limit 200""")}


@router.get("/open-exceptions")
def open_exceptions():
    return {"synthetic": True, "rows": _q(
        "select exception_type, open_exceptions, resolved_exceptions, total_exceptions, as_of_utc from reporting.fct_open_exceptions order by exception_type")}
