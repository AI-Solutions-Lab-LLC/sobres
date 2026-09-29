"""Options features against hand-computed known answers (0018 B1).

Scenarios: EO5 Rank, percentile and missing warmup
Scenarios: EO15 Ramp history over three prior events
Scenarios: OD6 Optional feature unavailable
Scenarios: OD8 IV cannot be computed honestly
"""

from __future__ import annotations

import math
from datetime import date

import pytest

from sobres.core.options import features as f


def test_eo5_rank_percentile_and_missing_warmup() -> None:
    """EO5 Rank, percentile and missing warmup."""
    # 251 observations at 0.40 plus the min 0.20 and max 0.60: 253 is enough.
    hist = [0.20, 0.60] + [0.40] * 250  # 252 sessions
    assert f.iv_rank(0.30, hist).value == pytest.approx(25.0)
    # values <= 0.30 in history: just the 0.20 -> 1/252
    assert f.iv_percentile(0.30, hist).value == pytest.approx(100.0 / 252)
    # not clamped: above the max gives rank over 100
    assert f.iv_rank(0.80, hist).value == pytest.approx(150.0)
    # zero range: rank unavailable, percentile still computed independently
    flat = [0.35] * 252
    assert f.iv_rank(0.35, flat) == f.Feature(None, "zero_range")
    assert f.iv_percentile(0.35, flat).value == pytest.approx(100.0)
    # short history, invalid iv: unavailable, never zero
    assert f.iv_rank(0.30, hist[:251]) == f.Feature(None, "insufficient_history")
    assert f.iv_percentile(0.30, hist[:251]).value is None
    assert f.iv_rank(float("nan"), hist).reason == "invalid_iv"
    assert f.iv_rank(0.30, [0.2, -0.1] + [0.4] * 250).reason == "invalid_iv"


def test_constant_maturity_total_variance() -> None:
    """20d at 0.30 and 40d at 0.40 give w=(1.8+6.4)/2 over 365, iv=sqrt(4.1/30)."""
    got = f.constant_maturity_iv([(20, 0.30), (40, 0.40)]).value
    assert got == pytest.approx(math.sqrt(4.1 / 30))
    # linear-in-vol interpolation would give 0.35: total variance differs
    assert got != pytest.approx(0.35, abs=1e-3)  # distinguishable from vol-linear 0.35
    assert f.constant_maturity_iv([(20, 0.30), (30, 0.33), (40, 0.4)]).value == 0.33
    # never extrapolated
    assert f.constant_maturity_iv([(35, 0.3), (60, 0.4)]).reason == "missing_bracket"
    assert f.constant_maturity_iv([(10, 0.3), (20, 0.4)]).reason == "missing_bracket"
    assert f.constant_maturity_iv([]).reason == "missing_bracket"
    assert f.constant_maturity_iv([(20, 0.3), (40, 0.0)]).reason == "invalid_iv"


class _Fixed:
    convention = "test-american-binomial"

    def __init__(self, result: float | None = 0.4) -> None:
        self.result = result

    def solve(self, **_: object) -> float:
        if self.result is None:
            raise f.SolverFailureError("bracket did not converge in 100 steps")
        return self.result


def _solve(solver: f.AmericanIvSolver, **over: object) -> f.IvSolve:
    kw: dict[str, object] = {
        "price": 5.0,
        "spot": 100.0,
        "strike": 100.0,
        "years": 0.1,
        "rate": 0.04,
        "dividend_yield": 0.01,
    }
    kw.update(over)
    return f.solve_iv(solver, **kw)  # type: ignore[arg-type]


def test_od8_iv_cannot_be_computed_honestly() -> None:
    """OD8 IV cannot be computed honestly."""
    ok = _solve(_Fixed(0.4))
    assert ok.iv == 0.4 and ok.reason is None and ok.convention == "test-american-binomial"
    for over, reason in [
        ({"rate": None}, "missing_rate"),
        ({"dividend_yield": None}, "missing_dividend"),
        ({"exercise_style": "european"}, "unsupported_exercise"),
        ({"price": 0.5, "strike": 90.0}, "price_bounds"),  # below intrinsic 10
        ({"price": 100.0}, "price_bounds"),  # at the call upper bound S
        ({"price": 100.0, "right": "P"}, "price_bounds"),  # at the put upper bound K
        ({"years": 0.0}, "invalid_input"),
        ({"spot": float("nan")}, "invalid_input"),
    ]:
        res = _solve(_Fixed(0.4), **over)
        assert res.iv is None and res.reason == reason, over
        assert res.convention == "test-american-binomial"
    fail = _solve(_Fixed(None))
    assert fail.iv is None and fail.reason == "no_convergence"
    assert "100 steps" in fail.diagnostic
    assert _solve(_Fixed(-1.0)).reason == "no_convergence"


def test_ramp_history() -> None:
    """EO15 Ramp history over three prior events: +3.1, -0.4, +2.2 gives 2 and +2.2."""
    start, cutoff = date(2025, 1, 20), date(2026, 3, 1)
    ev = [
        f.PriorEventIv(date(2025, 4, 30), 0.500, 0.531),
        f.PriorEventIv(date(2025, 7, 30), 0.480, 0.476),
        f.PriorEventIv(date(2025, 10, 29), 0.400, 0.422),
    ]
    h = f.ramp_history(ev, regime_start=start, cutoff=cutoff)
    assert h.status == "ok"
    assert h.ramps == pytest.approx((3.1, -0.4, 2.2))
    assert h.positive_count == 2
    assert h.median_ramp == pytest.approx(2.2)

    # two in-window events: insufficient, not scored
    two = f.ramp_history(ev[1:], regime_start=start, cutoff=cutoff)
    assert two == f.RampHistory("insufficient_history", qualifying_events=2)
    assert two.positive_count is None and two.median_ramp is None

    # a pre-window event, a future event and an unavailable-IV event do not count
    noisy = [
        f.PriorEventIv(date(2024, 10, 30), 0.5, 0.9),
        f.PriorEventIv(date(2026, 3, 1), 0.5, 0.9),
        f.PriorEventIv(date(2025, 1, 29), None, 0.9),
        *ev,
    ]
    assert f.ramp_history(noisy, regime_start=start, cutoff=cutoff).ramps == h.ramps

    # only the latest three qualifying events are used
    older = [f.PriorEventIv(date(2025, 1, 30), 0.3, 0.6), *ev]
    assert f.ramp_history(older, regime_start=start, cutoff=cutoff).ramps == h.ramps


def test_overlays() -> None:
    """OD6 Optional feature unavailable: overlays are None with a reason, never zero."""
    closes = [1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0]
    assert f.sma(closes, 3).value == pytest.approx(7.0)
    assert f.sma(closes, 3, offset=5).value == pytest.approx(2.0)
    assert f.sma_slope(closes, 3).value == pytest.approx(7.0 / 2.0 - 1.0)
    assert f.sma(closes, 9) == f.Feature(None, "insufficient_history")
    assert f.sma_slope(closes, 5).reason == "insufficient_history"

    # Wilder ATR(3): TRs 2, 3, 3 then 2 -> (8/3) then (8/3*2 + 2)/3 = 22/9
    hi = [10.0, 11.0, 12.0, 13.0, 14.0]
    lo = [8.0, 9.0, 9.0, 10.0, 12.0]
    cl = [9.0, 10.0, 11.0, 12.0, 13.0]
    assert f.wilder_atr(hi[:4], lo[:4], cl[:4], 3).value == pytest.approx(8 / 3)
    assert f.wilder_atr(hi, lo, cl, 3).value == pytest.approx(22 / 9)
    assert f.wilder_atr(hi[:3], lo[:3], cl[:3], 3).reason == "insufficient_history"

    # distances in ATR units over a 4-session window: high 14, low 9 (last 4 lows 9,10,12 -> 9)
    assert f.high_distance_atr(hi, lo, cl, window=4, atr_window=3).value == pytest.approx(
        (14.0 - 13.0) / (22 / 9)
    )
    assert f.low_distance_atr(hi, lo, cl, window=4, atr_window=3).value == pytest.approx(
        (13.0 - 9.0) / (22 / 9)
    )
    assert f.high_distance_atr(hi, lo, cl, window=252, atr_window=3).value is None

    # historical vol from two log returns ln(1.1), ln(0.9)
    r1, r2 = math.log(1.1), math.log(0.9)
    hv = f.historical_vol([100.0, 110.0, 99.0], 2)
    assert hv.value == pytest.approx(abs(r1 - r2) / math.sqrt(2) * math.sqrt(252))
    assert f.historical_vol([100.0, 110.0], 2).reason == "insufficient_history"
    assert f.historical_vol([100.0, -1.0, 99.0], 2).reason == "invalid_price"
    assert f.iv_minus_hv(0.5, hv).value == pytest.approx(0.5 - hv.value)  # type: ignore[operator]
    assert f.iv_minus_hv(0.5, f.Feature(None, "insufficient_history")).value is None
    assert f.iv_minus_hv(None, hv).reason == "invalid_iv"

    # VIX percentile: 30 against [10, 20, 30, 40] is 3/4
    assert f.vix_percentile(30.0, [10.0, 20.0, 30.0, 40.0], window=4).value == 75.0
    assert f.vix_percentile(None, [10.0] * 4, window=4).reason == "missing_vix"
    assert f.vix_percentile(30.0, [10.0] * 3, window=4).reason == "insufficient_history"

    # the bundle with no history: everything unavailable, nothing zero
    out = f.overlay_features([1.0], [1.0], [1.0], vix_now=None, vix_history=[], feature_iv=None)
    assert out and all(v.value is None and v.reason for v in out.values())
