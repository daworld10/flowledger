"""Integration/smoke tests against the running stack (needs FastAPI on localhost:8000). Synthetic data only.
Creates a few extra synthetic payments for the seeded sample merchant on every run."""
import json
import os
import time
import urllib.error
import urllib.request
import uuid

import pytest

BASE = os.environ.get("FLOWLEDGER_API", "http://localhost:8000")
MERCHANT = "00000000-0000-4000-8000-000000000001"  # seeded "Synthetic Merchant A"
RUN = uuid.uuid4().hex[:8]


def call(method, path, body=None, key=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data=data, method=method)
    if body is not None:
        req.add_header("Content-Type", "application/json")
    if key:
        req.add_header("Idempotency-Key", key)
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            raw = r.read()
            return r.status, (json.loads(raw) if raw else None)
    except urllib.error.HTTPError as e:
        raw = e.read()
        try:
            return e.code, json.loads(raw)
        except Exception:
            return e.code, raw.decode()[:200]


@pytest.fixture(scope="session", autouse=True)
def api_up():
    try:
        status, _ = call("GET", "/health")
    except Exception as e:  # noqa: BLE001
        pytest.skip(f"API not reachable at {BASE}: {e}")
    assert status == 200


def new_payment(amount=1234):
    status, body = call("POST", "/payments", {"merchant_id": MERCHANT, "amount_cents": amount, "currency": "USD"},
                        key=f"it-{RUN}-{uuid.uuid4()}")
    assert status in (200, 201), (status, body)
    return body["id"]


def test_health():
    assert call("GET", "/health")[1] == {"status": "ok"}


def test_create_is_idempotent():
    key = f"it-{RUN}-idem"
    req = {"merchant_id": MERCHANT, "amount_cents": 4321, "currency": "USD"}
    s1, b1 = call("POST", "/payments", req, key=key)
    s2, b2 = call("POST", "/payments", req, key=key)
    assert s1 in (200, 201) and s2 < 300
    assert b1["id"] == b2["id"]


def test_same_key_different_body_is_rejected():
    key = f"it-{RUN}-conflict"
    call("POST", "/payments", {"merchant_id": MERCHANT, "amount_cents": 1111, "currency": "USD"}, key=key)
    status, _ = call("POST", "/payments", {"merchant_id": MERCHANT, "amount_cents": 2222, "currency": "USD"}, key=key)
    assert 400 <= status < 500


@pytest.mark.parametrize("amount", [0, -5])
def test_invalid_amount_is_rejected(amount):
    status, _ = call("POST", "/payments", {"merchant_id": MERCHANT, "amount_cents": amount, "currency": "USD"}, key=f"it-{RUN}-bad{amount}")
    assert 400 <= status < 500


def test_capture_and_refund_rules():
    pid = new_payment(5000)
    assert call("POST", f"/payments/{pid}/refund", {"amount_cents": 100}, key=f"it-{RUN}-r0-{pid}")[0] >= 400  # not captured yet
    assert call("POST", f"/payments/{pid}/capture", key=f"it-{RUN}-c1-{pid}")[0] < 300
    assert call("POST", f"/payments/{pid}/capture", key=f"it-{RUN}-c2-{pid}")[0] >= 400  # already captured
    assert call("POST", f"/payments/{pid}/refund", {"amount_cents": 5001}, key=f"it-{RUN}-r1-{pid}")[0] >= 400  # more than captured
    assert call("POST", f"/payments/{pid}/refund", {"amount_cents": 100}, key=f"it-{RUN}-r2-{pid}")[0] < 300


def test_unknown_payment_is_404():
    assert call("GET", f"/payments/{uuid.uuid4()}")[0] == 404


def test_resolve_endpoint_validation():
    assert call("POST", f"/recon/exceptions/{uuid.uuid4()}/resolve", {"note": "synthetic test note"})[0] == 404
    assert call("POST", f"/recon/exceptions/{uuid.uuid4()}/resolve", {"note": "x"})[0] == 422


def test_reconciliation_and_reports_smoke():
    status, body = call("GET", "/recon/summary")
    assert status == 200 and body["synthetic"] is True and "open_exceptions" in body
    for name in ("meta", "money", "attempts", "risk", "reconciliation", "open-exceptions"):
        status, body = call("GET", f"/reports/{name}")
        assert status in (200, 503), (name, status)  # 503 = dbt tables not built
        if status == 200:
            assert body["synthetic"] is True


def test_payment_flows_through_the_pipeline():
    """API -> outbox -> Kafka -> consumer -> read model: the captured payment becomes visible via the API."""
    pid = new_payment(7777)
    assert call("POST", f"/payments/{pid}/capture", key=f"it-{RUN}-flow-{pid}")[0] < 300
    deadline = time.time() + 40
    last = None
    while time.time() < deadline:
        status, body = call("GET", f"/payments/{pid}")
        last = (status, body.get("payment", {}).get("status") if isinstance(body, dict) else body)
        if status == 200 and body["payment"]["status"] == "CAPTURED":
            assert body["payment"]["amount_cents"] == 7777
            return
        time.sleep(2)
    pytest.fail(f"payment not projected as CAPTURED within 40 s, last seen: {last}")


def test_ops_status_shape():
    status, body = call("GET", "/ops/status")
    assert status == 200 and body["synthetic"] is True
    assert body["status"] in ("ok", "attention")
    assert body["outbox"]["unpublished"] >= 0
    assert {"payment-state-processor", "risk-processor"} <= {c["consumer"] for c in body["consumers"]}
    assert all(c["lag_events"] >= 0 for c in body["consumers"])


def test_ops_status_shape():
    status, body = call("GET", "/ops/status")
    assert status == 200 and body["synthetic"] is True
    assert body["status"] in ("ok", "attention")
    assert body["outbox"]["unpublished"] >= 0
    assert {"payment-state-processor", "risk-processor"} <= {c["consumer"] for c in body["consumers"]}
    assert all(c["lag_events"] >= 0 for c in body["consumers"])
