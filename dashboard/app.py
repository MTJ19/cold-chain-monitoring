"""Cold chain dashboard.

Run:   streamlit run dashboard/app.py
Demo:  DEMO=1 streamlit run dashboard/app.py        (local sample data, no AWS needed)

Environment variables for real mode:
    AWS_REGION      default ap-south-1
    ATHENA_OUTPUT   s3://YOUR-BUCKET/athena-results/
    STATE_TABLE     default ColdChainState
"""
import os
import re
import sys
import time
from pathlib import Path

import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from data import TEMP_MAX, TEMP_MIN, demo_live_status, summarize, trend_frame  # noqa: E402

DEMO = os.environ.get("DEMO") == "1"
REGION = os.environ.get("AWS_REGION", "ap-south-1")
ATHENA_OUTPUT = os.environ.get("ATHENA_OUTPUT", "")
STATE_TABLE = os.environ.get("STATE_TABLE", "ColdChainState")
ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{1,40}$")

SUMMARY_SQL = f"""
SELECT shipment_id,
       count(*) AS readings,
       count_if(temp_c > {TEMP_MAX} OR temp_c < {TEMP_MIN}) AS out_of_range,
       round(100.0 * count_if(temp_c > {TEMP_MAX} OR temp_c < {TEMP_MIN}) / count(*), 2) AS pct_out_of_range,
       round(max(temp_c), 1) AS max_temp_c,
       round(min(temp_c), 1) AS min_temp_c
FROM coldchain.readings
GROUP BY shipment_id
ORDER BY pct_out_of_range DESC
"""


def run_athena(sql: str) -> pd.DataFrame:
    import boto3

    if not ATHENA_OUTPUT:
        raise RuntimeError("Set ATHENA_OUTPUT, for example s3://your-bucket/athena-results/")
    athena = boto3.client("athena", region_name=REGION)
    qid = athena.start_query_execution(
        QueryString=sql,
        QueryExecutionContext={"Database": "coldchain"},
        ResultConfiguration={"OutputLocation": ATHENA_OUTPUT},
    )["QueryExecutionId"]
    while True:
        status = athena.get_query_execution(QueryExecutionId=qid)["QueryExecution"]["Status"]
        if status["State"] in ("SUCCEEDED", "FAILED", "CANCELLED"):
            break
        time.sleep(0.5)
    if status["State"] != "SUCCEEDED":
        raise RuntimeError(status.get("StateChangeReason", status["State"]))
    rows = []
    for page in athena.get_paginator("get_query_results").paginate(QueryExecutionId=qid):
        for r in page["ResultSet"]["Rows"]:
            rows.append([c.get("VarCharValue") for c in r["Data"]])
    return pd.DataFrame(rows[1:], columns=rows[0])


@st.cache_data(ttl=60)
def demo_history() -> pd.DataFrame:
    from seed_history import generate_shipments

    return pd.DataFrame([r for rows in generate_shipments().values() for r in rows])


@st.cache_data(ttl=60)
def load_summary() -> pd.DataFrame:
    if DEMO:
        return summarize(demo_history())
    df = run_athena(SUMMARY_SQL)
    for col in ("readings", "out_of_range", "pct_out_of_range", "max_temp_c", "min_temp_c"):
        df[col] = pd.to_numeric(df[col])
    return df


@st.cache_data(ttl=60)
def load_trend(shipment_id: str) -> pd.DataFrame:
    if not ID_PATTERN.match(shipment_id):
        raise ValueError("bad shipment id")
    if DEMO:
        return trend_frame(demo_history(), shipment_id)
    df = run_athena(
        f"SELECT shipment_id, ts, temp_c FROM coldchain.readings WHERE shipment_id = '{shipment_id}' ORDER BY ts"
    )
    df["ts"] = pd.to_numeric(df["ts"])
    df["temp_c"] = pd.to_numeric(df["temp_c"])
    return trend_frame(df, shipment_id)


def load_live() -> pd.DataFrame:
    if DEMO:
        return demo_live_status()
    import boto3

    table = boto3.resource("dynamodb", region_name=REGION).Table(STATE_TABLE)
    items = table.scan().get("Items", [])
    rows = [
        {
            "shipment_id": i["shipment_id"],
            "status": i.get("last_status"),
            "temp_c": float(i.get("last_temp_c", 0)),
            "humidity": float(i.get("last_humidity", 0)),
            "last_ts": int(i.get("last_ts", 0)),
        }
        for i in items
    ]
    return pd.DataFrame(rows, columns=["shipment_id", "status", "temp_c", "humidity", "last_ts"])


st.set_page_config(page_title="Cold chain monitor", layout="wide")
st.title("Cold chain monitor")
if DEMO:
    st.info("Demo mode: showing local sample data, not AWS.")

try:
    st.subheader("Live shipments")
    live = load_live()
    if live.empty:
        st.write("No live shipments yet. Start the simulator.")
    else:
        live["last_reading (UTC)"] = pd.to_datetime(live["last_ts"], unit="ms")
        st.dataframe(live.drop(columns=["last_ts"]), hide_index=True)

    st.subheader("Spoilage across past shipments")
    summary = load_summary()
    if summary.empty:
        st.write("No history yet. Run tools/seed_history.py or the simulator.")
    else:
        st.caption(f"Share of readings outside {TEMP_MIN:.0f} to {TEMP_MAX:.0f} C, per shipment")
        st.bar_chart(summary.set_index("shipment_id")["pct_out_of_range"])
        st.dataframe(summary, hide_index=True)

        st.subheader("Temperature trend")
        chosen = st.selectbox("Shipment", summary["shipment_id"].tolist())
        st.line_chart(load_trend(chosen))
except Exception as exc:  # show a readable message instead of a stack trace
    st.error(f"Could not load data: {exc}")
