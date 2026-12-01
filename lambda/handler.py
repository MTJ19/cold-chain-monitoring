"""AWS Lambda entry point. Called by the IoT Core rule once per sensor reading.

Event (the MQTT JSON message):
    {"shipment_id": "SHP-001", "ts": 1763450000000, "temp_c": 5.1, "humidity": 61.2}
"""
import json
import os
import time
from decimal import Decimal

import boto3
from boto3.dynamodb.conditions import Key

from spoilage import evaluate, should_alert

READINGS_TABLE = os.environ.get("READINGS_TABLE", "ColdChainReadings")
STATE_TABLE = os.environ.get("STATE_TABLE", "ColdChainState")
ALERT_TOPIC_ARN = os.environ.get("ALERT_TOPIC_ARN", "")

TEMP_MIN = float(os.environ.get("TEMP_MIN", "2"))
TEMP_MAX = float(os.environ.get("TEMP_MAX", "8"))
HUMIDITY_MAX = float(os.environ.get("HUMIDITY_MAX", "80"))
HORIZON_SEC = float(os.environ.get("HORIZON_SEC", "120"))
MIN_SLOPE = float(os.environ.get("MIN_SLOPE", "0.02"))
WATCH_MARGIN = float(os.environ.get("WATCH_MARGIN", "2.5"))
WINDOW = int(os.environ.get("WINDOW", "30"))
MIN_POINTS = int(os.environ.get("MIN_POINTS", "10"))
COOLDOWN_SEC = float(os.environ.get("ALERT_COOLDOWN_SEC", "120"))

_dynamodb = boto3.resource("dynamodb")
_readings = _dynamodb.Table(READINGS_TABLE)
_state = _dynamodb.Table(STATE_TABLE)
_sns = boto3.client("sns")


def _dec(value):
    return Decimal(str(value))


def load_recent(shipment_id, ts):
    """The previous WINDOW-1 readings of this shipment, oldest first."""
    resp = _readings.query(
        KeyConditionExpression=Key("shipment_id").eq(shipment_id) & Key("ts").lt(_dec(ts)),
        ScanIndexForward=False,
        Limit=WINDOW - 1,
    )
    items = list(reversed(resp["Items"]))
    return [
        {"ts": int(i["ts"]), "temp_c": float(i["temp_c"]), "humidity": float(i["humidity"])}
        for i in items
    ]


def send_alert(reading, result):
    shipment_id = reading["shipment_id"]
    subject = f"[COLD CHAIN] {result.status} - {shipment_id}"
    body = (
        f"Shipment: {shipment_id}\n"
        f"Status: {result.status}\n"
        f"{result.message}\n\n"
        f"Temperature: {reading['temp_c']} C\n"
        f"Humidity: {reading['humidity']} %\n"
        f"Reading time (UTC): {time.strftime('%Y-%m-%d %H:%M:%S', time.gmtime(reading['ts'] / 1000))}\n"
    )
    if not ALERT_TOPIC_ARN:
        print("ALERT_TOPIC_ARN not set; would have sent:", subject)
        return
    _sns.publish(TopicArn=ALERT_TOPIC_ARN, Subject=subject[:100], Message=body)


def lambda_handler(event, context):
    try:
        shipment_id = str(event["shipment_id"])
        temp_c = float(event["temp_c"])
        humidity = float(event["humidity"])
    except (KeyError, TypeError, ValueError):
        # Bad message: log and drop it. Raising would make Lambda retry it for nothing.
        print("Ignoring malformed event:", json.dumps(event, default=str))
        return {"status": "ignored"}

    now_ms = int(time.time() * 1000)
    ts = int(event.get("ts", now_ms))
    reading = {"shipment_id": shipment_id, "ts": ts, "temp_c": temp_c, "humidity": humidity}

    window = load_recent(shipment_id, ts) + [reading]
    result = evaluate(
        window,
        temp_min=TEMP_MIN,
        temp_max=TEMP_MAX,
        humidity_max=HUMIDITY_MAX,
        horizon_sec=HORIZON_SEC,
        min_points=MIN_POINTS,
        min_slope=MIN_SLOPE,
        watch_margin=WATCH_MARGIN,
    )

    _readings.put_item(
        Item={
            "shipment_id": shipment_id,
            "ts": ts,
            "temp_c": _dec(temp_c),
            "humidity": _dec(humidity),
            "status": result.status,
        }
    )

    state = _state.get_item(Key={"shipment_id": shipment_id}).get("Item", {})
    now_s = time.time()
    last_alert_status = state.get("last_alert_status", "OK")
    last_alert_ts = float(state.get("last_alert_ts", 0))

    if should_alert(
        {"last_alert_status": last_alert_status, "last_alert_ts": last_alert_ts},
        result.status,
        now_s,
        COOLDOWN_SEC,
    ):
        send_alert(reading, result)
        last_alert_status, last_alert_ts = result.status, now_s
    elif result.status == "OK" and now_s - last_alert_ts >= COOLDOWN_SEC:
        # Calm for a full cooldown: forget the old incident so the next one alerts at once.
        last_alert_status = "OK"

    _state.put_item(
        Item={
            "shipment_id": shipment_id,
            "last_status": result.status,
            "last_message": result.message,
            "last_temp_c": _dec(temp_c),
            "last_humidity": _dec(humidity),
            "last_ts": ts,
            "last_alert_status": last_alert_status,
            "last_alert_ts": _dec(last_alert_ts),
        }
    )

    print(json.dumps({"shipment_id": shipment_id, "temp_c": temp_c, "status": result.status}))
    return {"shipment_id": shipment_id, "status": result.status}
