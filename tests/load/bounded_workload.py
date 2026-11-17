"""Bounded synthetic workload: N payments, one sequential client, one run. Not a stress test."""
import sys, time, json, statistics, subprocess
sys.path.insert(0, "tests/integration")
from test_api_integration import call, MERCHANT, RUN

N = 200
TIMEOUT_S = 120

def counts():
    return call("GET", "/ops/status")[1]

t0 = time.time()
lat = []
ids = []
for i in range(N):
    amount = 1000 + (i * 37) % 9000
    s = time.perf_counter()
    status, body = call("POST", "/payments", {"merchant_id": MERCHANT, "amount_cents": amount, "currency": "USD"}, key=f"load-{RUN}-{i}")
    lat.append((time.perf_counter() - s) * 1000)
    assert status in (200, 201), (status, body)
    ids.append(body["id"])
send_s = time.time() - t0

drain_start = time.time()
drained = False
while time.time() - drain_start < TIMEOUT_S:
    st = counts()
    lag = {c["consumer"]: c["lag_events"] for c in st["consumers"]}
    if st["outbox"]["unpublished"] == 0 and all(v == 0 for v in lag.values()):
        drained = True
        break
    time.sleep(0.5)
drain_s = time.time() - drain_start

lat.sort()
pct = lambda p: lat[min(len(lat) - 1, int(len(lat) * p))]
print(json.dumps({
    "payments_sent": N, "distinct_ids": len(set(ids)),
    "send_seconds": round(send_s, 2), "payments_per_second": round(N / send_s, 1),
    "api_latency_ms": {"p50": round(pct(.5), 1), "p95": round(pct(.95), 1), "max": round(lat[-1], 1), "mean": round(statistics.mean(lat), 1)},
    "drained_within_timeout": drained, "seconds_to_drain_after_last_request": round(drain_s, 1),
    "final_lag": lag, "final_unpublished": st["outbox"]["unpublished"],
}, indent=2))
