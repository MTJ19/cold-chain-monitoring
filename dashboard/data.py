"""Data helpers for the dashboard (no Streamlit or AWS imports, so they are easy to test)."""
import time

import pandas as pd

TEMP_MIN, TEMP_MAX = 2.0, 8.0


def summarize(df: pd.DataFrame) -> pd.DataFrame:
    """One row per shipment: how much of its trip was out of range. Worst first."""
    out = (df["temp_c"] > TEMP_MAX) | (df["temp_c"] < TEMP_MIN)
    grouped = df.assign(out=out).groupby("shipment_id")
    s = grouped.agg(
        readings=("temp_c", "size"),
        out_of_range=("out", "sum"),
        max_temp_c=("temp_c", "max"),
        min_temp_c=("temp_c", "min"),
    ).reset_index()
    s["pct_out_of_range"] = (100 * s["out_of_range"] / s["readings"]).round(2)
    return s.sort_values("pct_out_of_range", ascending=False).reset_index(drop=True)


def trend_frame(df: pd.DataFrame, shipment_id: str) -> pd.DataFrame:
    """Temperature over time for one shipment, with the two limits as flat lines."""
    d = df[df["shipment_id"] == shipment_id].sort_values("ts")
    out = pd.DataFrame(
        {"temperature (C)": d["temp_c"].to_numpy()},
        index=pd.to_datetime(d["ts"].to_numpy(), unit="ms"),
    )
    out["upper limit"] = TEMP_MAX
    out["lower limit"] = TEMP_MIN
    return out


def demo_live_status() -> pd.DataFrame:
    """Sample 'live' table for demo mode."""
    now = int(time.time() * 1000)
    return pd.DataFrame(
        [
            {"shipment_id": "SHP-001", "status": "OK", "temp_c": 5.1, "humidity": 61.0, "last_ts": now},
            {"shipment_id": "SHP-002", "status": "RISK", "temp_c": 6.9, "humidity": 62.3, "last_ts": now},
        ]
    )
