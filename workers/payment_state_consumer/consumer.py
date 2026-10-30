"""Payment-state consumer: Kafka -> immutable event history, read model, movements ledger.

Delivery is at-least-once. processed_events bookkeeping, history, read model and ledger are
written in ONE transaction; the Kafka offset is committed only after that commits.
Malformed messages are kept in projection.dead_letters. Unknown event types are kept in the
immutable history and otherwise ignored.
"""
import json
import os
import signal
import sys
import time
import uuid
from datetime import datetime, timezone

import psycopg
from psycopg.types.json import Jsonb
from confluent_kafka import Consumer, KafkaError, TopicPartition

DATABASE_URL = os.environ["DATABASE_URL"]
BOOTSTRAP = os.environ["KAFKA_BOOTSTRAP"]
TOPIC = os.environ["TOPIC"]
NAME = "payment-state-processor"
stop = False


def log(level, msg, **kw):
    print(json.dumps({"ts": datetime.now(timezone.utc).isoformat(), "level": level,
                      "svc": NAME, "msg": msg, **kw}), flush=True)


def _stop(*_):
    global stop
    stop = True


signal.signal(signal.SIGTERM, _stop)
signal.signal(signal.SIGINT, _stop)


def _uuid(v):
    return str(uuid.UUID(str(v)))


def _ts(v):
    t = datetime.fromisoformat(v)
    if t.tzinfo is None:
        raise ValueError("timestamp must include a timezone")
    return t


def _money(p):
    amount = int(p["amount_cents"])
    if amount <= 0:
        raise ValueError("amount_cents must be positive")
    if p["currency"] != "USD":
        raise ValueError("unsupported currency")
    return amount


def parse(msg):
    env = json.loads(msg.value().decode("utf-8"))
    ev = {
        "event_id": _uuid(env["event_id"]),
        "event_type": str(env["event_type"]),
        "aggregate_id": _uuid(env["aggregate_id"]),
        "created_at": _ts(env["created_at"]),
        "payload": env["payload"],
    }
    t, p = ev["event_type"], ev["payload"]
    if t == "payment.created":
        if _uuid(p["id"]) != ev["aggregate_id"]:
            raise ValueError("payload id does not match aggregate_id")
        ev.update(merchant_id=_uuid(p["merchant_id"]), amount_cents=_money(p),
                  currency=p["currency"], status=str(p["status"]), payment_created_at=_ts(p["created_at"]))
    elif t in ("payment.captured", "payment.failed", "payment.refunded"):
        if _uuid(p["payment_id"]) != ev["aggregate_id"]:
            raise ValueError("payload payment_id does not match aggregate_id")
        ev.update(merchant_id=_uuid(p["merchant_id"]), amount_cents=_money(p),
                  currency=p["currency"], occurred_at=_ts(p["occurred_at"]))
        if t == "payment.refunded":
            ev["refund_id"] = _uuid(p["refund_id"])
        else:
            ev["status"] = str(p["status"])
    return ev


def process(conn, msg):
    try:
        ev = parse(msg)
    except Exception as e:  # malformed: keep the evidence, do not block the partition
        with conn.transaction():
            conn.execute(
                "insert into projection.dead_letters (consumer_name, kafka_partition, kafka_offset, raw_value, error) "
                "values (%s,%s,%s,%s,%s) on conflict do nothing",
                (NAME, msg.partition(), msg.offset(), (msg.value() or b"").decode("utf-8", "replace"),
                 f"{type(e).__name__}: {e}"))
        return "dead-lettered"

    t = ev["event_type"]
    with conn.transaction():
        first = conn.execute(
            "insert into projection.processed_events (consumer_name, event_id, kafka_partition, kafka_offset) "
            "values (%s,%s,%s,%s) on conflict do nothing returning event_id",
            (NAME, ev["event_id"], msg.partition(), msg.offset())).fetchone()
        if first is None:
            return "duplicate-skipped"
        conn.execute(
            "insert into projection.event_history "
            "(event_id, event_type, aggregate_id, payload, event_created_at, kafka_partition, kafka_offset) "
            "values (%s,%s,%s,%s,%s,%s,%s)",
            (ev["event_id"], t, ev["aggregate_id"], Jsonb(ev["payload"]), ev["created_at"],
             msg.partition(), msg.offset()))
        if t == "payment.created":
            conn.execute(
                "insert into projection.payment_read_model "
                "(payment_id, merchant_id, amount_cents, currency, status, payment_created_at, last_event_id, updated_at) "
                "values (%s,%s,%s,%s,%s,%s,%s,now()) on conflict (payment_id) do nothing",
                (ev["aggregate_id"], ev["merchant_id"], ev["amount_cents"], ev["currency"], ev["status"],
                 ev["payment_created_at"], ev["event_id"]))
        elif t in ("payment.captured", "payment.failed"):
            row = conn.execute(
                "update projection.payment_read_model set status = %s, last_event_id = %s, updated_at = now() "
                "where payment_id = %s returning payment_id",
                (ev["status"], ev["event_id"], ev["aggregate_id"])).fetchone()
            if t == "payment.captured":
                conn.execute(
                    "insert into projection.movements "
                    "(movement_id, payment_id, merchant_id, movement_type, amount_cents, currency, occurred_at) "
                    "values (%s,%s,%s,'CAPTURE',%s,%s,%s) on conflict (movement_id) do nothing",
                    (ev["event_id"], ev["aggregate_id"], ev["merchant_id"], ev["amount_cents"],
                     ev["currency"], ev["occurred_at"]))
            if row is None:
                return f"applied:{t}:no-read-model-row"
        elif t == "payment.refunded":
            conn.execute(
                "insert into projection.movements "
                "(movement_id, payment_id, merchant_id, movement_type, amount_cents, currency, occurred_at, refund_id) "
                "values (%s,%s,%s,'REFUND',%s,%s,%s,%s) on conflict (movement_id) do nothing",
                (ev["event_id"], ev["aggregate_id"], ev["merchant_id"], ev["amount_cents"],
                 ev["currency"], ev["occurred_at"], ev["refund_id"]))
            conn.execute(
                "update projection.payment_read_model set last_event_id = %s, updated_at = now(), "
                "refunded_cents = (select coalesce(sum(amount_cents), 0) from projection.movements "
                "where payment_id = %s and movement_type = 'REFUND') where payment_id = %s",
                (ev["event_id"], ev["aggregate_id"], ev["aggregate_id"]))
        else:
            return f"stored-unhandled:{t}"
    return f"applied:{t}"


def main():
    consumer = Consumer({
        "bootstrap.servers": BOOTSTRAP,
        "group.id": NAME,
        "enable.auto.commit": False,
        "auto.offset.reset": "earliest",
    })
    consumer.subscribe([TOPIC])
    conn = psycopg.connect(DATABASE_URL, autocommit=True)
    failures = 0
    log("info", "started", topic=TOPIC)
    try:
        while not stop:
            msg = consumer.poll(1.0)
            if msg is None:
                continue
            if msg.error():
                if msg.error().code() != KafkaError._PARTITION_EOF:
                    log("error", "kafka error", error=str(msg.error()))
                continue
            try:
                result = process(conn, msg)
                consumer.commit(message=msg, asynchronous=False)  # only after the DB commit
                failures = 0
                log("info", result, partition=msg.partition(), offset=msg.offset())
            except Exception as e:
                failures += 1
                log("error", "processing failed", error=f"{type(e).__name__}: {e}",
                    failures=failures, partition=msg.partition(), offset=msg.offset())
                if failures >= 10:
                    log("error", "too many consecutive failures, exiting")
                    sys.exit(1)
                try:
                    conn.close()
                    conn = psycopg.connect(DATABASE_URL, autocommit=True)
                except Exception:
                    pass
                consumer.seek(TopicPartition(msg.topic(), msg.partition(), msg.offset()))
                time.sleep(min(2 ** failures, 30))
    finally:
        consumer.close()
        conn.close()
        log("info", "stopped")


if __name__ == "__main__":
    main()
