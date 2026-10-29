import json
import logging
import os
import sys
import time

import psycopg
from confluent_kafka import Producer

logging.basicConfig(
    level=logging.INFO,
    format='{"ts":"%(asctime)s","level":"%(levelname)s","msg":"%(message)s"}',
)
log = logging.getLogger("outbox_publisher")

DATABASE_URL = os.environ["DATABASE_URL"]
TOPIC = os.environ.get("TOPIC", "payment-events")
CRASH_AFTER_PUBLISH = os.environ.get("CRASH_AFTER_PUBLISH", "0") == "1"
BATCH = 100
MAX_CONSECUTIVE_FAILURES = 10

producer = Producer(
    {
        "bootstrap.servers": os.environ["KAFKA_BOOTSTRAP"],
        "enable.idempotence": True,
        "acks": "all",
        "linger.ms": 20,
        "client.id": "outbox-publisher",
    }
)


def publish_batch(conn):
    with conn.transaction():
        rows = conn.execute(
            "select id, aggregate_id, event_type, payload, created_at "
            "from app.outbox_events where published_at is null "
            "order by created_at, id limit %s for update skip locked",
            (BATCH,),
        ).fetchall()
        if not rows:
            return 0
        failures = []

        def on_delivery(err, msg):
            if err is not None:
                failures.append(str(err))

        for event_id, aggregate_id, event_type, payload, created_at in rows:
            envelope = {
                "event_id": str(event_id),
                "event_type": event_type,
                "aggregate_id": str(aggregate_id),
                "created_at": created_at.isoformat(),
                "payload": payload,
            }
            producer.produce(
                TOPIC,
                key=str(aggregate_id),
                value=json.dumps(envelope),
                headers=[("event_id", str(event_id).encode())],
                on_delivery=on_delivery,
            )
        not_sent = producer.flush(30)
        if failures or not_sent:
            raise RuntimeError(f"delivery failed: {failures[:3]} not_sent={not_sent}")
        if CRASH_AFTER_PUBLISH:
            log.error("CRASH_AFTER_PUBLISH set: exiting after Kafka ack, before marking rows published")
            os._exit(1)
        conn.execute(
            "update app.outbox_events set published_at = now() where id = any(%s)",
            ([r[0] for r in rows],),
        )
        return len(rows)


def main():
    failures = 0
    with psycopg.connect(DATABASE_URL, autocommit=True) as conn:
        while True:
            try:
                n = publish_batch(conn)
                failures = 0
                if n:
                    log.info("published %d events", n)
                else:
                    time.sleep(1)
            except Exception as exc:
                failures += 1
                log.error("publish failed (%d/%d): %s", failures, MAX_CONSECUTIVE_FAILURES, exc)
                if failures >= MAX_CONSECUTIVE_FAILURES:
                    sys.exit(1)
                time.sleep(min(2**failures, 30))


if __name__ == "__main__":
    main()
