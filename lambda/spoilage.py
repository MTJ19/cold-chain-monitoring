"""Spoilage logic: threshold check plus a simple trend prediction.

Pure Python, no AWS imports, so it can be unit tested on a laptop.

A reading is a dict: {"ts": <epoch ms>, "temp_c": <float>, "humidity": <float>}.
"""
from dataclasses import dataclass
from typing import List, Optional

SEVERITY = {"OK": 0, "RISK": 1, "BREACH": 2}


@dataclass
class Result:
    status: str  # "OK", "RISK" or "BREACH"
    message: str
    slope_c_per_s: Optional[float] = None
    seconds_to_breach: Optional[float] = None


def linear_slope(points):
    """Least-squares slope of (x, y) pairs. Returns None if it cannot be computed."""
    n = len(points)
    if n < 2:
        return None
    mean_x = sum(p[0] for p in points) / n
    mean_y = sum(p[1] for p in points) / n
    denom = sum((p[0] - mean_x) ** 2 for p in points)
    if denom == 0:
        return None
    return sum((p[0] - mean_x) * (p[1] - mean_y) for p in points) / denom


def evaluate(
    readings: List[dict],
    temp_min: float = 2.0,
    temp_max: float = 8.0,
    humidity_max: float = 80.0,
    horizon_sec: float = 120.0,
    min_points: int = 10,
    min_slope: float = 0.02,
    watch_margin: float = 2.5,
) -> Result:
    """Judge the newest reading (the last item), using the older ones as the trend.

    BREACH: the newest reading is already outside the limits.
    RISK:   the trend line will reach a temperature limit within horizon_sec,
            and the temperature is already within watch_margin of that limit.
    OK:     everything else.
    """
    if not readings:
        raise ValueError("readings must not be empty")

    cur = readings[-1]
    temp = cur["temp_c"]
    hum = cur["humidity"]

    if temp > temp_max or temp < temp_min:
        return Result(
            "BREACH",
            f"Temperature {temp:.1f} C is outside the allowed range {temp_min:.1f}-{temp_max:.1f} C",
        )
    if hum > humidity_max:
        return Result("BREACH", f"Humidity {hum:.0f}% is above the limit of {humidity_max:.0f}%")

    if len(readings) >= min_points:
        points = [(r["ts"] / 1000.0, r["temp_c"]) for r in readings]
        slope = linear_slope(points)
        if slope is not None:
            seconds = None
            limit = None
            if slope >= min_slope and temp >= temp_max - watch_margin:
                limit = temp_max
                seconds = (temp_max - temp) / slope
            elif slope <= -min_slope and temp <= temp_min + watch_margin:
                limit = temp_min
                seconds = (temp - temp_min) / (-slope)
            if seconds is not None and seconds <= horizon_sec:
                direction = "rising" if slope > 0 else "falling"
                return Result(
                    "RISK",
                    f"Temperature {temp:.1f} C is {direction} {abs(slope) * 60:.2f} C/min; "
                    f"will reach {limit:.1f} C in about {seconds:.0f} s",
                    slope_c_per_s=slope,
                    seconds_to_breach=seconds,
                )
        return Result("OK", "Within limits", slope_c_per_s=slope)

    return Result("OK", "Within limits (not enough readings for a trend yet)")


def should_alert(state: dict, status: str, now_s: float, cooldown_sec: float = 120.0) -> bool:
    """Decide whether to send an alert, so people do not get an email every second.

    state holds last_alert_status and last_alert_ts from the previous alert.
    - Never alert on OK.
    - Always alert when the situation gets worse than the last alert (OK -> RISK -> BREACH).
    - Otherwise remind only after cooldown_sec has passed.
    """
    if status == "OK":
        return False
    last_status = state.get("last_alert_status", "OK")
    last_ts = state.get("last_alert_ts", 0)
    if SEVERITY[status] > SEVERITY[last_status]:
        return True
    return (now_s - last_ts) >= cooldown_sec
