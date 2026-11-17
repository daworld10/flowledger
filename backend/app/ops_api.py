"""Operational status (health/lag/error metrics) and structured API logs. Synthetic data only.
Request counters are in-process (reset on restart). Logs are bounded: only 4xx/5xx and slow requests, route templates only."""
import json
import logging
import os
import sys
import time
from collections import Counter
from datetime import datetime, timezone

import psycopg
from fastapi import APIRouter, Request
from psycopg.rows import dict_row

router = APIRouter(prefix="/ops", tags=["operations"])
DSN = os.environ["DATABASE_URL"]
STARTED = time.time()
COUNTS = Counter()
SLOW_MS = 500
BACKLOG_ALERT_SECONDS = 60

_log = logging.getLogger("flowledger.api")
_log.setLevel(logging.INFO)
_log.propagate = False
if not _log.handlers:
    _h = logging.StreamHandler(sys.stdout)
    _h.setFormatter(logging.Formatter("%(message)s"))
    _log.addHandler(_h)


def _emit(level, msg, **fields):
    _log.info(json.dumps({"ts": datetime.now(timezone.utc).isoformat(), "level": level, "svc": "api", "msg": msg, **fields}))


async def ops_middleware(request: Request, call_next):
    t0 = time.perf_counter()
    try:
        response = await call_next(request)
    except Exception:
        COUNTS["total"] += 1
        COUNTS["5xx"] += 1
        _emit("error", "unhandled_exception", method=request.method, ms=round((time.perf_counter() - t0) * 1000))
        raise
    ms = round((time.perf_counter() - t0) * 1000)
    route = request.scope.get("route")
    path = getattr(route, "path", None) or "unmatched"
    COUNTS["total"] += 1
    COUNTS[f"{response.status_code // 100}xx"] += 1
    if response.status_code >= 400 or ms >= SLOW_MS:
        level = "error" if response.status_code >= 500 else "warning" if response.status_code >= 400 else "info"
        _emit(level, "request", method=request.method, route=path, status=response.status_code, ms=ms)
    return response


def _iso(v):
    return v.isoformat() if hasattr(v, "isoformat") else v


@router.get("/status")
def status():
    attention = []
    with psycopg.connect(DSN, row_factory=dict_row) as c:
        ob = c.execute("""select count(*) filter (where published_at is null)::int as unpublished,
                                 count(*) filter (where published_at is not null)::int as published,
                                 coalesce(extract(epoch from (now() - min(created_at) filter (where published_at is null))), 0)::int as oldest_unpublished_seconds
                          from app.outbox_events""").fetchone()
        if ob["oldest_unpublished_seconds"] > BACKLOG_ALERT_SECONDS:
            attention.append(f"outbox backlog: oldest unpublished event is {ob['oldest_unpublished_seconds']} s old")
        consumers = []
        for schema in ("projection", "risk"):
            for r in c.execute(f"select consumer_name, count(*)::int as processed, max(processed_at) as last_processed_at "
                               f"from {schema}.processed_events group by consumer_name").fetchall():
                lag = c.execute(f"select count(*)::int as n from app.outbox_events o where o.published_at is not null and not exists "
                                f"(select 1 from {schema}.processed_events p where p.event_id = o.id and p.consumer_name = %s)",
                                (r["consumer_name"],)).fetchone()["n"]
                consumers.append({"consumer": r["consumer_name"], "processed": r["processed"], "lag_events": lag,
                                  "last_processed_at": _iso(r["last_processed_at"])})
        dl = c.execute("select consumer_name, count(*)::int as n, max(received_at) as last_at from projection.dead_letters group by 1 order by 1").fetchall()
        dead_total = sum(r["n"] for r in dl)
        if dead_total:
            attention.append(f"{dead_total} dead-lettered (malformed) record(s) preserved for inspection")
        exc = c.execute("select count(*)::int as n from recon.exception_status where status = 'OPEN'").fetchone()["n"]
    if COUNTS["5xx"]:
        attention.append(f"{COUNTS['5xx']} server error(s) since API start")
    return {
        "synthetic": True,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "status": "attention" if attention else "ok",
        "attention": attention,
        "api": {"uptime_seconds": int(time.time() - STARTED), "requests": dict(COUNTS), "note": "counters reset when the API restarts"},
        "outbox": ob,
        "consumers": consumers,
        "archive_consumer": "lag is not stored in the database; check the Kafka consumer group (kafka-consumer-groups.sh)",
        "dead_letters": {"total": dead_total, "by_consumer": [{**r, "last_at": _iso(r["last_at"])} for r in dl]},
        "reconciliation": {"open_exceptions": exc},
    }
