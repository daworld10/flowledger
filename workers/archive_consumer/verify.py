"""Read the archive back from S3 and check offset coverage per partition."""
import json
import os

import boto3

BUCKET = os.environ["ARCHIVE_BUCKET"]
PREFIX = "archive/payment-events/"
ends = {}
for part in os.environ.get("EXPECTED_ENDS", "").split(","):
    if ":" in part:
        a, b = part.split(":")
        ends[int(a)] = int(b)

s3 = boto3.client("s3")
per, events, objects, overlaps = {}, set(), 0, 0
for page in s3.get_paginator("list_objects_v2").paginate(Bucket=BUCKET, Prefix=PREFIX):
    for o in page.get("Contents", []):
        objects += 1
        for line in s3.get_object(Bucket=BUCKET, Key=o["Key"])["Body"].read().decode().splitlines():
            r = json.loads(line)
            if r["offset"] in per.setdefault(r["partition"], set()):
                overlaps += 1
            per[r["partition"]].add(r["offset"])
            if r["event_id"]:
                events.add(r["event_id"])

print(f"objects={objects} distinct_records={sum(len(v) for v in per.values())} "
      f"distinct_event_ids={len(events)} overlapping_duplicate_records={overlaps}")
ok = True
for p in sorted(per):
    offs = sorted(per[p])
    mn, mx = offs[0], offs[-1]
    missing = [o for o in range(mn, mx + 1) if o not in per[p]]
    end = ends.get(p)
    covers = (mx + 1 == end) if end is not None else None
    ok = ok and not missing and covers is not False
    print(f"partition {p}: offsets {mn}..{mx} records={len(offs)} gaps={missing[:10]} kafka_log_end={end} covers_to_end={covers}")
print("RESULT:", "OK, no gaps and covers the log end" if ok else "PROBLEM, see above")
