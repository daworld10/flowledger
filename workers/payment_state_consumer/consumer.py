import json
import logging
import os
import signal
import sys
import time
from datetime import datetime
from uuid import UUID

import psycopg
from confluent_kafka import Consumer, TopicPartition
from psycopg.types.json import Jsonb

logging.basicConfig(
    level=logging.INFO,
    format='{"ts":"%(asctime)s","level":"%(levelname)s","msg":"%(message)s"}',
)
log = logging.getLogger("payment_state_consumer")

NAME = "payment-state-processor"
DATABASE_URL = os.environ["DATABASE_URL"]
TOPIC = os.environ.get("TOPIC", "payment-events")
MAX_CONSECUTIVE_FAILURES = 10
running = True


def stop(*_):
    global running
    running = False


signal.signal(signal.SIGTERM, stop)
signal.signal(signal.SIGINT, stop)

consumer = Consumer(
    {
        "bootstrap.servers": os.environ["KAFKA_BOOTSTRAP"],
        "group.id": NAME,
        "client.id": NAME,
        "enable.auto.commit": False,
        "auto.offset.reset": "earliest",
        "session.timeout.ms": 15000,
    }
)
consumer.subscribe([TOPIC])


def parse(msg):
    env = json.loads(msg.value())
    event_id = UUID(env["event_id"])
    aggregate_id = UUID(env["aggregate_id"])
    created_at = datetime.fromisoformat(env["created_at"])
    event_type = env["event_type"]
    payload = env["payload"]
    if not isinstance(event_type, str) or not isinstance(payload, dict):
        raise ValueError("bad envelope")
    if event_type == "payment.created":
        UUID(payload["id"])
        UUID(payload["merchant_id"])
        amount = payload["amount_cents"]
        if not (isinstance(amount, int) and amount > 0 and payload["currency"] == "USD"):
            raise ValueError("bad payment payload")
        datetime.fromisoformat(payload["created_at"])
        str(payload["status"])
    return event_id, aggregate_id, created_at, event_type, payload


def process(conn, msg):
    try:
        event_id, aggregate_id, created_at, event_type, payload = parse(msg)
    except Exception as exc:
        with conn.transaction():
            conn.execute(
                "insert into projection.dead_letters "
                "(consumer_name, kafka_partition, kafka_offset, raw_value, error) "
                "values (%s, %s, %s, %s, %s) on conflict do nothing",
                (
                    NAME,
                    msg.partition(),
                    msg.offset(),
                    (msg.value() or b"").decode("utf-8", "replace"),
                    f"{type(exc).__name__}: {exc}",
                ),
            )
        return "dead-lettered"
    with conn.transaction():
        first_time = conn.execute(
            "insert into projection.processed_events "
            "(consumer_name, event_id, kafka_partition, kafka_offset) "
            "values (%s, %s, %s, %s) on conflict do nothing returning event_id",
            (NAME, event_id, msg.partition(), msg.offset()),
        ).fetchone()
        if not first_time:
            return "duplicate-skipped"
        conn.execute(
            "insert into projection.event_history "
            "(event_id, event_type, aggregate_id, payload, event_created_at, kafka_partition, kafka_offset) "
            "values (%s, %s, %s, %s, %s, %s, %s) on conflict (event_id) do nothing",
            (event_id, event_type, aggregate_id, Jsonb(payload), created_at, msg.partition(), msg.offset()),
        )
        if event_type == "payment.created":
            conn.execute(
                "insert into projection.payment_read_model "
                "(payment_id, merchant_id, amount_cents, currency, status, payment_created_at, last_event_id) "
                "values (%s, %s, %s, %s, %s, %s, %s) on conflict (payment_id) do nothing",
                (
                    payload["id"],
                    payload["merchant_id"],
                    payload["amount_cents"],
                    payload["currency"],
                    payload["status"],
                    payload["created_at"],
                    event_id,
                ),
            )
    return "applied"


def main():
    failures = 0
    with psycopg.connect(DATABASE_URL, autocommit=True) as conn:
        while running:
            msg = consumer.poll(1.0)
            if msg is None:
                continue
            if msg.error():
                log.error("kafka error: %s", msg.error())
                continue
            try:
                result = process(conn, msg)
                consumer.commit(message=msg, asynchronous=False)
                failures = 0
                log.info("%s partition=%d offset=%d", result, msg.partition(), msg.offset())
            except Exception as exc:
                failures += 1
                log.error("processing failed (%d/%d): %s", failures, MAX_CONSECUTIVE_FAILURES, exc)
                if failures >= MAX_CONSECUTIVE_FAILURES:
                    sys.exit(1)
                consumer.seek(TopicPartition(msg.topic(), msg.partition(), msg.offset()))
                time.sleep(min(2**failures, 30))
    consumer.close()


if __name__ == "__main__":
    main()
