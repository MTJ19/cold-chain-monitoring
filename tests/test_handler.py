"""Test the Lambda handler with fake AWS clients (no AWS account needed)."""
import importlib
import time
from decimal import Decimal

import pytest


class FakeTable:
    def __init__(self):
        self.items = []

    def put_item(self, Item):
        key = Item["shipment_id"]
        if "ts" in Item:
            self.items = [i for i in self.items if not (i["shipment_id"] == key and i["ts"] == Item["ts"])]
        else:
            self.items = [i for i in self.items if i["shipment_id"] != key]
        self.items.append(Item)

    def get_item(self, Key):
        for i in self.items:
            if i["shipment_id"] == Key["shipment_id"]:
                return {"Item": i}
        return {}

    def query(self, KeyConditionExpression, ScanIndexForward, Limit):
        # The handler asks for: shipment_id == X and ts < T, newest first.
        values = KeyConditionExpression.get_expression()["values"]
        shipment_id = values[0].get_expression()["values"][1]
        ts_limit = values[1].get_expression()["values"][1]
        rows = [i for i in self.items if i["shipment_id"] == shipment_id and i["ts"] < ts_limit]
        rows.sort(key=lambda i: i["ts"], reverse=(ScanIndexForward is False))
        return {"Items": rows[:Limit]}


class FakeDynamo:
    def __init__(self):
        self.tables = {}

    def Table(self, name):
        return self.tables.setdefault(name, FakeTable())


class FakeSNS:
    def __init__(self):
        self.published = []

    def publish(self, **kwargs):
        self.published.append(kwargs)


@pytest.fixture
def handler(monkeypatch):
    import boto3

    dynamo, sns = FakeDynamo(), FakeSNS()
    monkeypatch.setenv("AWS_DEFAULT_REGION", "ap-south-1")
    monkeypatch.setenv("ALERT_TOPIC_ARN", "arn:aws:sns:ap-south-1:123456789012:coldchain-alerts")
    monkeypatch.setattr(boto3, "resource", lambda *a, **k: dynamo)
    monkeypatch.setattr(boto3, "client", lambda *a, **k: sns)
    import handler as h

    importlib.reload(h)
    return h, dynamo, sns


def send(h, shipment, ts_ms, temp, hum=60.0):
    return h.lambda_handler(
        {"shipment_id": shipment, "ts": ts_ms, "temp_c": temp, "humidity": hum}, None
    )


def test_normal_reading_is_stored_and_does_not_alert(handler):
    h, dynamo, sns = handler
    out = send(h, "SHP-1", int(time.time() * 1000), 5.0)
    assert out["status"] == "OK"
    assert len(dynamo.Table("ColdChainReadings").items) == 1
    assert dynamo.Table("ColdChainReadings").items[0]["status"] == "OK"
    assert sns.published == []


def test_breach_sends_one_email_and_not_a_second_one_straight_away(handler):
    h, dynamo, sns = handler
    now = int(time.time() * 1000)
    send(h, "SHP-1", now, 9.5)
    send(h, "SHP-1", now + 1000, 9.6)
    assert len(sns.published) == 1
    assert sns.published[0]["Subject"] == "[COLD CHAIN] BREACH - SHP-1"
    assert "9.5" in sns.published[0]["Message"]


def test_rising_trend_sends_risk_before_breach(handler):
    h, dynamo, sns = handler
    now = int(time.time() * 1000)
    statuses = []
    for s in range(60):
        temp = 5.0 + 0.06 * s  # crosses 8 C at s = 50
        statuses.append(send(h, "SHP-1", now + s * 1000, round(temp, 2))["status"])
    assert statuses.index("RISK") < statuses.index("BREACH")
    subjects = [p["Subject"] for p in sns.published]
    assert subjects == ["[COLD CHAIN] RISK - SHP-1", "[COLD CHAIN] BREACH - SHP-1"]


def test_state_table_remembers_latest_reading(handler):
    h, dynamo, sns = handler
    send(h, "SHP-1", int(time.time() * 1000), 5.2, 61.0)
    state = dynamo.Table("ColdChainState").items[0]
    assert state["last_status"] == "OK"
    assert state["last_temp_c"] == Decimal("5.2")


def test_malformed_message_is_ignored_without_error(handler):
    h, dynamo, sns = handler
    assert h.lambda_handler({"hello": "world"}, None) == {"status": "ignored"}
    assert dynamo.Table("ColdChainReadings").items == []
