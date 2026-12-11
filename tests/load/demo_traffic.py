"""Bounded demo traffic for the screen recording: 20 synthetic payments, one every 1.5 s."""
import sys, time
sys.path.insert(0, "tests/integration")
from test_api_integration import call, MERCHANT, RUN

N = 50
print(f"FlowLedger demo: creating {N} synthetic payments, one every 1.5 s", flush=True)
for i in range(N):
    amount = 2500 + (i * 173) % 7000
    status, body = call("POST", "/payments", {"merchant_id": MERCHANT, "amount_cents": amount, "currency": "USD"}, key=f"demo-{RUN}-{i}")
    assert status in (200, 201), (status, body)
    print(f"{i + 1}/{N} created payment {body['id'][:8]} for ${amount / 100:.2f}", flush=True)
    time.sleep(1.5)
print("FINISHED - all payments sent", flush=True)
