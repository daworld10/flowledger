"""Raw event archive: Kafka -> private S3, with offset lineage.

Offsets are committed only after S3 confirms the object write. A failed write seeks
back to the batch's first offset and retries (bounded); events are never skipped.
Credentials come from the EC2 instance role (no keys in code or config).
Objects are keyed by first offset, so a re-written batch overwrites rather than
duplicates (a re-read after a crash may leave an overlapping object: verify.py counts that).
"""
import base64
import json
import os
import signal
import sys
import time
from datetime import datetime, timezone

import boto3
from botocore.config import Config
from confluent_kafka import Consumer, KafkaError, TopicPartition

BOOTSTRAP = os.environ["KAFKA_BOOTSTRAP"]
TOPIC = os.environ["TOPIC"]
BUCKET = os.environ["ARCHIVE_BUCKET"]
PREFIX = "archive/payment-events/"
NAME = "archive-consumer"
BATCH_MAX = int(os.environ.get("BATCH_MAX", "100"))
BATCH_SECONDS = float(os.environ.get("BATCH_SECONDS", "10"))
sim_failures = int(os.environ.get("SIMULATE_PUT_FAILURES", "0"))  # test hook only

s3 = boto3.client("s3", config=Config(retries={"max_attempts": 3, "mode": "standard"},
                                      connect_timeout=5, read_timeout=15))
stop = False
buffers = {}  # partition -> {"first": int, "last": int, "since": float, "records": [...]}


def log(level, msg, **kw):
    print(json.dumps({"ts": datetime.now(timezone.utc).isoformat(), "level": level,
                      "svc": NAME, "msg": msg, **kw}), flush=True)


def _stop(*_):
    global stop
    stop = True


signal.signal(signal.SIGTERM, _stop)
signal.signal(signal.SIGINT, _stop)


def to_record(msg):
    raw = msg.value() or b""
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        text = None
    headers = {k: (v.decode("utf-8", "replace") if v else None) for k, v in (msg.headers() or [])}
    return {
        "topic": msg.topic(),
        "partition": msg.partition(),
        "offset": msg.offset(),
        "kafka_timestamp_ms": msg.timestamp()[1],
        "key": msg.key().decode("utf-8", "replace") if msg.key() else None,
        "event_id": headers.get("event_id"),
        "value_b64": base64.b64encode(raw).decode("ascii"),
        "value_text": text,
    }


def put_and_commit(consumer, p, buf):
    global sim_failures
    key = f"{PREFIX}partition={p}/first-{buf['first']:020d}.jsonl"
    body = ("\n".join(json.dumps(r, sort_keys=True) for r in buf["records"]) + "\n").encode("utf-8")
    if sim_failures > 0:
        sim_failures -= 1
        raise RuntimeError("simulated S3 put failure (test hook)")
    s3.put_object(Bucket=BUCKET, Key=key, Body=body, ContentType="application/x-ndjson",
                  Metadata={"first-offset": str(buf["first"]), "last-offset": str(buf["last"]),
                            "record-count": str(len(buf["records"]))})
    log("info", "object written", key=key, first=buf["first"], last=buf["last"], count=len(buf["records"]))
    consumer.commit(offsets=[TopicPartition(TOPIC, p, buf["last"] + 1)], asynchronous=False)
    log("info", "offset committed", partition=p, next_offset=buf["last"] + 1)


def main():
    consumer = Consumer({
        "bootstrap.servers": BOOTSTRAP,
        "group.id": NAME,
        "enable.auto.commit": False,
        "auto.offset.reset": "earliest",
    })
    consumer.subscribe([TOPIC])
    failures = 0
    log("info", "started", bucket=BUCKET, batch_max=BATCH_MAX, batch_seconds=BATCH_SECONDS,
        simulate_put_failures=sim_failures)

    def flush(p):
        nonlocal failures
        buf = buffers.get(p)
        if not buf:
            return
        try:
            put_and_commit(consumer, p, buf)
            del buffers[p]
            failures = 0
        except Exception as e:
            failures += 1
            log("error", "archive write failed; will retry from first offset",
                error=f"{type(e).__name__}: {e}", partition=p, first=buf["first"], failures=failures)
            del buffers[p]
            consumer.seek(TopicPartition(TOPIC, p, buf["first"]))
            if failures >= 10:
                log("error", "too many consecutive failures, exiting")
                sys.exit(1)
            time.sleep(min(2 ** failures, 30))

    try:
        while not stop:
            msg = consumer.poll(1.0)
            now = time.monotonic()
            if msg is not None:
                if msg.error():
                    if msg.error().code() != KafkaError._PARTITION_EOF:
                        log("error", "kafka error", error=str(msg.error()))
                else:
                    p = msg.partition()
                    buf = buffers.get(p)
                    if buf and msg.offset() != buf["last"] + 1:
                        flush(p)  # non-contiguous (should not happen): never mix ranges
                        buf = buffers.get(p)
                    if buf is None:
                        buf = buffers[p] = {"first": msg.offset(), "last": msg.offset(), "since": now, "records": []}
                    buf["records"].append(to_record(msg))
                    buf["last"] = msg.offset()
                    if len(buf["records"]) >= BATCH_MAX:
                        flush(p)
            for p in list(buffers):
                if buffers[p] and now - buffers[p]["since"] >= BATCH_SECONDS:
                    flush(p)
        for p in list(buffers):  # graceful shutdown: write what we hold, then exit
            flush(p)
    finally:
        consumer.close()
        log("info", "stopped")


if __name__ == "__main__":
    main()
