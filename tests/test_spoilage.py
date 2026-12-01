import random

import pytest

from scenarios import make_reading
from spoilage import Result, evaluate, linear_slope, should_alert

START_MS = 1_700_000_000_000
WINDOW = 30


def reading(t, temp, hum=60.0):
    return {"ts": START_MS + int(t * 1000), "temp_c": temp, "humidity": hum}


def run_scenario(scenario, seed, duration=300):
    """Statuses the Lambda would produce, one per second, for a simulated shipment."""
    rng = random.Random(seed)
    buf, out = [], []
    for t in range(duration):
        buf.append(make_reading(scenario, "S", t, START_MS + t * 1000, rng=rng))
        buf = buf[-WINDOW:]
        out.append(evaluate(buf).status)
    return out


# ---- basic maths -------------------------------------------------------------

def test_linear_slope_of_a_straight_line():
    pts = [(t, 5 + 0.05 * t) for t in range(10)]
    assert linear_slope(pts) == pytest.approx(0.05)


def test_linear_slope_needs_two_different_x():
    assert linear_slope([(1, 5)]) is None
    assert linear_slope([(1, 5), (1, 6)]) is None


# ---- thresholds --------------------------------------------------------------

def test_temperature_inside_range_is_ok():
    assert evaluate([reading(0, 5.0)]).status == "OK"


@pytest.mark.parametrize("temp", [8.1, 12.0, 1.9, -3.0])
def test_temperature_outside_range_is_breach(temp):
    assert evaluate([reading(0, temp)]).status == "BREACH"


def test_limits_themselves_are_allowed():
    assert evaluate([reading(0, 8.0)]).status == "OK"
    assert evaluate([reading(0, 2.0)]).status == "OK"


def test_high_humidity_is_breach():
    assert evaluate([reading(0, 5.0, hum=85)]).status == "BREACH"


# ---- prediction --------------------------------------------------------------

def test_rising_trend_close_to_limit_is_risk():
    rs = [reading(t, 6.0 + 0.05 * t) for t in range(12)]  # ends at 6.55, +0.05 C/s
    result = evaluate(rs)
    assert result.status == "RISK"
    assert result.seconds_to_breach == pytest.approx((8 - 6.55) / 0.05, rel=0.01)


def test_falling_trend_close_to_lower_limit_is_risk():
    rs = [reading(t, 4.0 - 0.05 * t) for t in range(12)]  # ends at 3.45
    assert evaluate(rs).status == "RISK"


def test_steady_temperature_is_ok():
    rs = [reading(t, 7.0) for t in range(30)]
    assert evaluate(rs).status == "OK"


def test_slow_rise_is_ok():
    rs = [reading(t, 6.0 + 0.005 * t) for t in range(30)]  # below the minimum slope
    assert evaluate(rs).status == "OK"


def test_fast_rise_far_from_limit_is_ok():
    rs = [reading(t, 4.0 + 0.05 * t) for t in range(10)]  # 4.45 C, outside the watch zone
    assert evaluate(rs).status == "OK"


def test_recovery_from_a_breach_is_not_flagged_as_cold_risk():
    rs = [reading(t, 8.5 - 0.08 * t) for t in range(30)]  # cooling back from 8.5 to 6.1
    assert evaluate(rs).status == "OK"


def test_no_prediction_with_too_few_readings():
    rs = [reading(t, 6.5 + 0.1 * t) for t in range(5)]
    assert evaluate(rs).status == "OK"


def test_empty_list_is_rejected():
    with pytest.raises(ValueError):
        evaluate([])


# ---- whole scenarios (what the demo will show) ------------------------------------

SEEDS = range(50)


@pytest.mark.parametrize("seed", SEEDS)
def test_normal_shipment_never_alerts(seed):
    assert set(run_scenario("normal", seed)) == {"OK"}


@pytest.mark.parametrize("seed", SEEDS)
def test_wobble_never_alerts(seed):
    assert set(run_scenario("wobble", seed, duration=400)) == {"OK"}


@pytest.mark.parametrize("seed", SEEDS)
def test_drift_warns_before_it_breaches(seed):
    s = run_scenario("drift", seed)
    assert "RISK" in s and "BREACH" in s
    assert s.index("RISK") < s.index("BREACH")
    assert s.index("BREACH") - s.index("RISK") >= 30  # at least 30 s of warning


@pytest.mark.parametrize("seed", SEEDS)
def test_drift_has_no_false_risk_after_recovery(seed):
    s = run_scenario("drift", seed)
    last_breach = max(i for i, x in enumerate(s) if x == "BREACH")
    assert "RISK" not in s[last_breach + 1:]


@pytest.mark.parametrize("seed", SEEDS)
def test_spike_is_a_breach_without_warning(seed):
    s = run_scenario("spike", seed)
    assert "BREACH" in s
    assert "RISK" not in s


# ---- alert de-duplication ----------------------------------------------------------

def test_ok_never_alerts():
    assert should_alert({}, "OK", 1000) is False


def test_first_risk_alerts():
    assert should_alert({}, "RISK", 1000) is True


def test_same_status_inside_cooldown_is_quiet():
    state = {"last_alert_status": "RISK", "last_alert_ts": 1000}
    assert should_alert(state, "RISK", 1050, cooldown_sec=120) is False


def test_same_status_after_cooldown_reminds():
    state = {"last_alert_status": "BREACH", "last_alert_ts": 1000}
    assert should_alert(state, "BREACH", 1130, cooldown_sec=120) is True


def test_escalation_alerts_immediately():
    state = {"last_alert_status": "RISK", "last_alert_ts": 1000}
    assert should_alert(state, "BREACH", 1001, cooldown_sec=120) is True


def test_lower_severity_inside_cooldown_is_quiet():
    state = {"last_alert_status": "BREACH", "last_alert_ts": 1000}
    assert should_alert(state, "RISK", 1010, cooldown_sec=120) is False
