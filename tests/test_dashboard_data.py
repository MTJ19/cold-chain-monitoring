import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "dashboard"))

from data import summarize, trend_frame  # noqa: E402
from seed_history import generate_shipments  # noqa: E402


def frame():
    return pd.DataFrame([r for rows in generate_shipments(seed=1, end_ms=1_700_000_000_000).values() for r in rows])


def test_seed_has_ten_shipments_of_360_readings():
    df = frame()
    assert df["shipment_id"].nunique() == 10
    assert (df.groupby("shipment_id").size() == 360).all()


def test_failure_shipments_rank_worst_and_clean_ones_are_clean():
    s = summarize(frame()).set_index("shipment_id")
    assert s.loc["SHP-103", "pct_out_of_range"] > 10  # failure story
    assert s.loc["SHP-107", "pct_out_of_range"] > 10  # failure story
    assert s.loc["SHP-101", "pct_out_of_range"] == 0  # clean story
    top_two = set(summarize(frame())["shipment_id"].head(2))
    assert top_two == {"SHP-103", "SHP-107"}


def test_trend_frame_has_limits_and_is_time_ordered():
    t = trend_frame(frame(), "SHP-103")
    assert list(t.columns) == ["temperature (C)", "upper limit", "lower limit"]
    assert t.index.is_monotonic_increasing
    assert (t["upper limit"] == 8.0).all() and (t["lower limit"] == 2.0).all()
