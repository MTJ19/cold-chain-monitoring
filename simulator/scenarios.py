"""Temperature stories used by the simulator. No AWS needed."""
import math
import random

BASE_TEMP = 5.0
SCENARIOS = ["normal", "drift", "spike", "wobble"]


def base_temp(scenario: str, t: float, rate: float = 0.05) -> float:
    """Noise-free temperature (C) at t seconds after the start."""
    if scenario == "normal":
        return BASE_TEMP

    if scenario == "drift":
        # Cooling fails at t=20 s: rises at `rate` C/s up to 10 C, then is repaired.
        start, peak, cool_rate = 20.0, 10.0, 0.08
        t_peak = start + (peak - BASE_TEMP) / rate
        if t < start:
            return BASE_TEMP
        if t < t_peak:
            return BASE_TEMP + rate * (t - start)
        return max(BASE_TEMP, peak - cool_rate * (t - t_peak))

    if scenario == "spike":
        # Door left open for 10 s.
        return 9.5 if 20.0 <= t < 30.0 else BASE_TEMP

    if scenario == "wobble":
        # Slow swing inside the safe range (peak 6.2 C). Must NOT raise an alert.
        start, rise_time, hold, fall_time, peak = 20.0, 180.0, 20.0, 120.0, 6.2
        if t < start:
            return BASE_TEMP
        if t < start + rise_time:
            return BASE_TEMP + (peak - BASE_TEMP) * (t - start) / rise_time
        if t < start + rise_time + hold:
            return peak
        t_fall = t - (start + rise_time + hold)
        if t_fall < fall_time:
            return peak - (peak - BASE_TEMP) * t_fall / fall_time
        return BASE_TEMP

    raise ValueError(f"unknown scenario: {scenario}")


def make_reading(scenario, shipment_id, t, now_ms, rate=0.05, rng=random):
    """One message exactly as it is sent to IoT Core."""
    temp = base_temp(scenario, t, rate) + rng.gauss(0, 0.1)
    humidity = 60 + 3 * math.sin(t / 30.0) + rng.gauss(0, 0.5)
    return {
        "shipment_id": shipment_id,
        "ts": int(now_ms),
        "temp_c": round(temp, 2),
        "humidity": round(humidity, 1),
    }
