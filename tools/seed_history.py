#!/usr/bin/env python3
"""Create realistic PAST shipments so Athena and the dashboard have history to show.

Each shipment is 6 hours of readings, one per minute, in the same JSON format the
IoT rule archives. Some shipments are clean, some have a cooling failure.

Write to a local folder (for the dashboard demo mode):
    python tools/seed_history.py --out seed_data

Upload to S3 (needs AWS credentials, e.g. `aws configure`):
    python tools/seed_history.py --bucket YOUR-BUCKET
"""
import argparse
import json
import random
import time
from pathlib import Path

# (shipment id, story)
PLAN = [
    ("SHP-101", "clean"), ("SHP-102", "clean"), ("SHP-103", "failure"),
    ("SHP-104", "clean"), ("SHP-105", "short_excursion"), ("SHP-106", "clean"),
    ("SHP-107", "failure"), ("SHP-108", "clean"), ("SHP-109", "short_excursion"),
    ("SHP-110", "clean"),
]
MINUTES = 360


def temp_at(story, minute, rng, event_start):
    """Temperature (C) at a given minute of the trip, centred on 5 C."""
    temp = 5.0
    if story == "failure":
        # Compressor fails: warms 0.06 C/min for 90 minutes (peak about 10.4 C), then is repaired.
        rise_end = event_start + 90
        if event_start <= minute < rise_end:
            temp += 0.06 * (minute - event_start)
        elif minute >= rise_end:
            temp += max(0.0, 0.06 * 90 - 0.12 * (minute - rise_end))
    elif story == "short_excursion":
        # Door open for about 10 minutes.
        if event_start <= minute < event_start + 10:
            temp = 8.8
    return temp + rng.gauss(0, 0.15)


def generate_shipments(seed=42, end_ms=None):
    """Return {shipment_id: [reading dicts]} for all planned shipments."""
    rng = random.Random(seed)
    end_ms = end_ms or int(time.time() * 1000)
    out = {}
    for i, (sid, story) in enumerate(PLAN):
        start_ms = end_ms - (len(PLAN) - i) * 24 * 3600 * 1000  # one shipment per day
        event_start = rng.randint(60, 200)
        rows = []
        for m in range(MINUTES):
            rows.append({
                "shipment_id": sid,
                "ts": start_ms + m * 60_000,
                "temp_c": round(temp_at(story, m, rng, event_start), 2),
                "humidity": round(60 + 4 * rng.random() + rng.gauss(0, 0.5), 1),
            })
        out[sid] = rows
    return out


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--out", help="write JSON-lines files to this local folder")
    p.add_argument("--bucket", help="upload to this S3 bucket under raw/seed/")
    p.add_argument("--seed", type=int, default=42)
    args = p.parse_args()
    if not args.out and not args.bucket:
        p.error("give --out FOLDER or --bucket NAME")

    data = generate_shipments(args.seed)
    s3 = None
    if args.bucket:
        import boto3
        s3 = boto3.client("s3")
    if args.out:
        Path(args.out).mkdir(parents=True, exist_ok=True)

    for sid, rows in data.items():
        body = "\n".join(json.dumps(r) for r in rows) + "\n"
        if args.out:
            (Path(args.out) / f"{sid}.json").write_text(body)
        if s3:
            s3.put_object(Bucket=args.bucket, Key=f"raw/seed/{sid}.json", Body=body.encode())
        print(f"{sid}: {len(rows)} readings")


if __name__ == "__main__":
    main()
