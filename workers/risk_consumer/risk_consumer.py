"""Advisory risk rules consumer. Flags are advisory, NOT proof of fraud.

Delivery is at-least-once. Dedupe: risk.processed_events is written in the same
transaction as the facts and evaluations; the Kafka offset is committed only after
that transaction commits. Rules use event time (not wall clock) so replays agree.
"""
import json
import os
import signal
import sys
import time
import uuid
from datetime import datetime, timezone

import psycopg
from confluent_kafka import Consumer, KafkaError

DATABASE_URL = os.environ["DATABASE_URL"]
BOOTSTRAP = os.environ["KAFKA_BOOTSTRAP"]
TOPIC = os.environ["TOPIC"]
NAME = "risk-processor"

# Rule parameters (each rule has an explicit version stored with every evaluation).
HIGH_AMOUNT_CENTS = 100_000          # R1: $1,000.00 or more
BURST_COUNT, BURST_SECONDS = 3, 60   # R2: 3+ payments, same merchant, within 60s
REPEAT_COUNT, REPEAT_SECONDS = 2, 600  # R3: same merchant + amount, 2+ within 10 min
MAX_WINDOW_SECONDS = max(BURST_SECONDS, REPEAT_SECONDS)

stop = False


def log(level, msg, **kw):
    print(json.dumps({"ts": datetime.now(timezone.utc).isoformat(), "level": level,
                      "svc": NAME, "msg": msg, **kw}), flush=True)


def _stop(*_):
    global stop
    stop = True


signal.signal(signal.SIGTERM, _stop)
signal.signal(signal.SIGINT, _stop)


def parse(msg):
    env = json.loads(msg.value().decode("utf-8"))
    out = {
        "event_id": str(uuid.UUID(env["event_id"])),
        "event_type": str(env["event_type"]),
        "aggregate_id": str(uuid.UUID(env["aggregate_id"])),
        "created_at": datetime.fromisoformat(env["created_at"]),
    }
    if out["created_at"].tzinfo is None:
        raise ValueError("created_at must include a timezone")
    if out["event_type"] == "payment.created":
        p = env["payload"]
        out["merchant_id"] = str(uuid.UUID(p["merchant_id"]))
        out["amount_cents"] = int(p["amount_cents"])
        if out["amount_cents"] <= 0:
            raise ValueError("amount_cents must be positive")
        if p["currency"] != "USD":
            raise ValueError("unsupported currency")
    return out


def evaluate(conn, ev):
    t = ev["created_at"]
    res = []
    amt = ev["amount_cents"]
    flag = amt >= HIGH_AMOUNT_CENTS
    res.append(("R1_HIGH_AMOUNT", 1, "FLAG" if flag else "PASS",
                f"amount {amt} cents {'>=' if flag else '<'} threshold {HIGH_AMOUNT_CENTS} cents"))

    n = conn.execute(
        "select count(*) from risk.payment_facts where merchant_id = %s "
        "and event_created_at > %s - (%s::int * interval '1 second') and event_created_at <= %s",
        (ev["merchant_id"], t, BURST_SECONDS, t)).fetchone()[0]
    flag = n >= BURST_COUNT
    res.append(("R2_MERCHANT_BURST", 1, "FLAG" if flag else "PASS",
                f"{n} payment(s) from this merchant within {BURST_SECONDS}s up to this event "
                f"(threshold {BURST_COUNT})"))

    n = conn.execute(
        "select count(*) from risk.payment_facts where merchant_id = %s and amount_cents = %s "
        "and event_created_at > %s - (%s::int * interval '1 second') and event_created_at <= %s",
        (ev["merchant_id"], amt, t, REPEAT_SECONDS, t)).fetchone()[0]
    flag = n >= REPEAT_COUNT
    res.append(("R3_REPEAT_AMOUNT", 1, "FLAG" if flag else "PASS",
                f"{n} payment(s) of {amt} cents from this merchant within {REPEAT_SECONDS}s "
                f"up to this event (threshold {REPEAT_COUNT})"))
    return res


def process(conn, msg):
    try:
        ev = parse(msg)
    except Exception as e:  # malformed: keep evidence, do not block the partition
        with conn.transaction():
            conn.execute(
                "insert into risk.dead_letters (consumer_name, kafka_partition, kafka_offset, raw_value, error) "
                "values (%s,%s,%s,%s,%s) on conflict do nothing",
                (NAME, msg.partition(), msg.offset(), msg.value(), f"{type(e).__name__}: {e}"))
        return "dead-lettered"

    with conn.transaction():
        first = conn.execute(
            "insert into risk.processed_events (consumer_name, event_id, kafka_partition, kafka_offset) "
            "values (%s,%s,%s,%s) on conflict do nothing returning event_id",
            (NAME, ev["event_id"], msg.partition(), msg.offset())).fetchone()
        if first is None:
            return "duplicate-skipped"
        if ev["event_type"] != "payment.created":
            return "ignored-type"
        conn.execute(
            "insert into risk.payment_facts (event_id, payment_id, merchant_id, amount_cents, event_created_at) "
            "values (%s,%s,%s,%s,%s) on conflict do nothing",
            (ev["event_id"], ev["aggregate_id"], ev["merchant_id"], ev["amount_cents"], ev["created_at"]))
        # Re-evaluate this merchant's nearby events so results do not depend on arrival order.
        neighbours = conn.execute(
            "select event_id, payment_id, merchant_id, amount_cents, event_created_at "
            "from risk.payment_facts where merchant_id = %s "
            "and event_created_at between %s - (%s::int * interval '1 second') "
            "and %s + (%s::int * interval '1 second') order by event_created_at, event_id",
            (ev["merchant_id"], ev["created_at"], MAX_WINDOW_SECONDS,
             ev["created_at"], MAX_WINDOW_SECONDS)).fetchall()
        flags = changes = 0
        for event_id, payment_id, merchant_id, amount_cents, created_at in neighbours:
            g = {"merchant_id": merchant_id, "amount_cents": amount_cents, "created_at": created_at}
            for rule_id, ver, outcome, reason in evaluate(conn, g):
                last = conn.execute(
                    "select outcome, revision from risk.evaluations "
                    "where event_id=%s and rule_id=%s and rule_version=%s order by revision desc limit 1",
                    (event_id, rule_id, ver)).fetchone()
                if last is not None and last[0] == outcome:
                    continue  # unchanged: write nothing (replays add no rows)
                conn.execute(
                    "insert into risk.evaluations (event_id, payment_id, rule_id, rule_version, revision, outcome, reason) "
                    "values (%s,%s,%s,%s,%s,%s,%s)",
                    (event_id, payment_id, rule_id, ver, 1 if last is None else last[1] + 1, outcome, reason))
                changes += 1
                flags += outcome == "FLAG"
        return f"evaluated flags={flags} revisions={changes}"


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
                consumer.commit(message=msg, asynchronous=False)  # only after DB commit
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
                consumer.seek(__import__("confluent_kafka").TopicPartition(
                    msg.topic(), msg.partition(), msg.offset()))
                time.sleep(min(2 ** failures, 30))
    finally:
        consumer.close()
        conn.close()
        log("info", "stopped")


if __name__ == "__main__":
    main()
