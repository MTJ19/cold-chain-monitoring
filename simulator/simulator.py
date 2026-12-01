#!/usr/bin/env python3
"""Simulated truck sensor. Publishes one JSON reading per second to AWS IoT Core.

Try it with no AWS at all:
    python simulator/simulator.py --dry-run --scenario drift --no-sleep

Send to AWS IoT Core:
    python simulator/simulator.py --scenario drift --shipment SHP-002 \
        --endpoint xxxxxxxx-ats.iot.ap-south-1.amazonaws.com \
        --cert certs/device.pem.crt --key certs/private.pem.key --ca certs/AmazonRootCA1.pem
"""
import argparse
import json
import random
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from scenarios import SCENARIOS, make_reading  # noqa: E402


def parse_args():
    p = argparse.ArgumentParser(description="Cold chain sensor simulator")
    p.add_argument("--scenario", choices=SCENARIOS, default="normal")
    p.add_argument("--shipment", default="SHP-001", help="shipment id, e.g. SHP-001")
    p.add_argument("--interval", type=float, default=1.0, help="seconds between readings")
    p.add_argument("--duration", type=int, default=300, help="stop after this many seconds (safety limit)")
    p.add_argument("--rate", type=float, default=0.05, help="drift rate in C per second")
    p.add_argument("--dry-run", action="store_true", help="print readings instead of sending")
    p.add_argument("--no-sleep", action="store_true", help="do not wait between readings (dry-run preview)")
    p.add_argument("--endpoint")
    p.add_argument("--cert")
    p.add_argument("--key")
    p.add_argument("--ca")
    args = p.parse_args()
    if not args.dry_run and not all([args.endpoint, args.cert, args.key, args.ca]):
        p.error("--endpoint, --cert, --key and --ca are required unless --dry-run is used")
    return args


def connect(args):
    from awscrt import mqtt
    from awsiot import mqtt_connection_builder

    conn = mqtt_connection_builder.mtls_from_path(
        endpoint=args.endpoint,
        cert_filepath=args.cert,
        pri_key_filepath=args.key,
        ca_filepath=args.ca,
        client_id=f"coldchain-{args.shipment}",
        clean_session=False,
        keep_alive_secs=30,
    )
    conn.connect().result()
    return conn, mqtt


def main():
    args = parse_args()
    topic = f"coldchain/{args.shipment}/telemetry"
    conn = mqtt = None
    if not args.dry_run:
        conn, mqtt = connect(args)
        print(f"Connected. Publishing to {topic}")

    start = time.time()
    n = 0
    try:
        while True:
            t = n * args.interval if args.no_sleep else time.time() - start
            if t >= args.duration:
                break
            now_ms = start * 1000 + t * 1000 if args.no_sleep else time.time() * 1000
            reading = make_reading(args.scenario, args.shipment, t, now_ms, rate=args.rate)
            payload = json.dumps(reading)
            if args.dry_run:
                print(f"t={t:5.0f}s  {payload}")
            else:
                conn.publish(topic=topic, payload=payload, qos=mqtt.QoS.AT_LEAST_ONCE)
                print(f"sent {payload}")
            n += 1
            if not args.no_sleep:
                time.sleep(args.interval)
    except KeyboardInterrupt:
        print("\nStopped by user.")
    finally:
        if conn is not None:
            conn.disconnect().result()


if __name__ == "__main__":
    main()
