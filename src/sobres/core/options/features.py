"""Pre-entry features for the earnings-options study (0018, design 2.6, 2.7, 5.1).

Pure arithmetic over numbers passed in. Every feature that cannot be computed
honestly comes back as ``None`` with a reason, never as zero (OD6, OD8). Research
tooling, not investment advice.

Day counts: option tenors are calendar days over 365, the convention of the
30-day constant-maturity series; equity series use ``PERIODS_PER_YEAR["daily"]``.
"""

from __future__ import annotations

import math
import statistics
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from typing import Protocol

from sobres.core.conventions import PERIODS_PER_YEAR
from sobres.core.errors import UsageError

DAYS_PER_YEAR = 365
TARGET_TENOR_DAYS = 30
IV_HISTORY_SESSIONS = 252
RAMP_EVENTS = 3
ATR_WINDOW = 14
SLOPE_SESSIONS = 5


@dataclass(frozen=True)
class Feature:
    """A feature value or the reason it is unavailable. Never both, never zero-filled."""

    value: float | None
    reason: str | None = None

    @property
    def available(self) -> bool:
        return self.value is not None


def _unavailable(reason: str) -> Feature:
    return Feature(None, reason)


def _valid_iv(iv: float) -> bool:
    return math.isfinite(iv) and iv > 0


# --- constant-maturity ATM IV -------------------------------------------------


def constant_maturity_iv(
    points: Sequence[tuple[float, float]], target_days: float = TARGET_TENOR_DAYS
) -> Feature:
    """ATM IV at a fixed tenor by linear interpolation of total variance.

    ``points`` are ``(days_to_expiry, iv)``. Total variance ``w = iv^2 * T`` with
    ``T = days / 365`` is linear in ``T`` between the bracketing expiries:
    ``w(T*) = w1 + (w2 - w1) (T* - T1) / (T2 - T1)`` and ``iv* = sqrt(w(T*) / T*)``
    (Gatheral, *The Volatility Surface*, ch. 1). Never extrapolated: with no expiry
    on one side of the target the feature is unavailable (``missing_bracket``).
    """
    if target_days <= 0:
        raise UsageError("target tenor must be positive")
    usable = sorted((d, v) for d, v in points if d > 0)
    if any(not _valid_iv(v) for _, v in usable):
        return _unavailable("invalid_iv")
    exact = [v for d, v in usable if d == target_days]
    if exact:
        return Feature(exact[0])
    below = [(d, v) for d, v in usable if d < target_days]
    above = [(d, v) for d, v in usable if d > target_days]
    if not below or not above:
        return _unavailable("missing_bracket")
    d1, v1 = below[-1]
    d2, v2 = above[0]
    t1, t2, t = d1 / DAYS_PER_YEAR, d2 / DAYS_PER_YEAR, target_days / DAYS_PER_YEAR
    w1, w2 = v1 * v1 * t1, v2 * v2 * t2
    w = w1 + (w2 - w1) * (t - t1) / (t2 - t1)
    return Feature(math.sqrt(w / t))


# --- IV rank and percentile ---------------------------------------------------


def _history_problem(current: float, history: Sequence[float], min_history: int) -> str | None:
    if not _valid_iv(current) or any(not _valid_iv(v) for v in history):
        return "invalid_iv"
    if len(history) < min_history:
        return "insufficient_history"
    return None


def iv_rank(
    current: float, history: Sequence[float], min_history: int = IV_HISTORY_SESSIONS
) -> Feature:
    """``100 (IV_now - min) / (max - min)`` over the trailing history, not clamped.

    ``history`` excludes the current observation. A zero range, short history or
    invalid IV is unavailable, never zero (EO5).
    """
    problem = _history_problem(current, history, min_history)
    if problem:
        return _unavailable(problem)
    lo, hi = min(history), max(history)
    if hi == lo:
        return _unavailable("zero_range")
    return Feature(100.0 * (current - lo) / (hi - lo))


def iv_percentile(
    current: float, history: Sequence[float], min_history: int = IV_HISTORY_SESSIONS
) -> Feature:
    """``100 * count(IV_hist <= IV_now) / N``, from the empirical observations.

    Computed independently of the rank, so it does not need a nonzero range.
    """
    problem = _history_problem(current, history, min_history)
    if problem:
        return _unavailable(problem)
    return Feature(100.0 * sum(1 for v in history if v <= current) / len(history))


# --- American-aware IV solver protocol ----------------------------------------


class SolverFailureError(Exception):
    """Raised by a solver that cannot converge; carries a short diagnostic."""


class AmericanIvSolver(Protocol):
    """Inverts a price to an implied vol under American exercise.

    Implementations account for discrete or continuous dividends and a rate
    curve. A European Black-Scholes inversion must not be passed off as one.
    ``convention`` names the method and is shown on every dependent feature.
    """

    convention: str

    def solve(
        self,
        *,
        price: float,
        spot: float,
        strike: float,
        years: float,
        rate: float,
        dividend_yield: float,
        right: str,
    ) -> float: ...


@dataclass(frozen=True)
class IvSolve:
    iv: float | None
    reason: str | None
    convention: str
    diagnostic: str = ""


def solve_iv(
    solver: AmericanIvSolver,
    *,
    price: float,
    spot: float,
    strike: float,
    years: float,
    rate: float | None,
    dividend_yield: float | None,
    right: str = "C",
    exercise_style: str = "american",
) -> IvSolve:
    """Validate inputs, then solve. Any failure is unavailable with a diagnostic (OD8).

    Failure modes: ``unsupported_exercise``, ``missing_rate``, ``missing_dividend``,
    ``invalid_input``, ``price_bounds`` (price under the American lower bound
    ``max(S-K,0)`` for a call or ``max(K-S,0)`` for a put, or at or above the
    upper bound ``S`` for a call and ``K`` for a put), ``no_convergence``. A missing
    rate or dividend is never defaulted to zero.
    """
    conv = solver.convention

    def fail(reason: str, diagnostic: str = "") -> IvSolve:
        return IvSolve(None, reason, conv, diagnostic)

    if exercise_style.lower() != "american":
        return fail("unsupported_exercise", exercise_style)
    if rate is None:
        return fail("missing_rate")
    if dividend_yield is None:
        return fail("missing_dividend")
    if right not in ("C", "P"):
        return fail("invalid_input", f"right={right}")
    values = (price, spot, strike, years, rate, dividend_yield)
    if not all(math.isfinite(v) for v in values) or min(price, spot, strike, years) <= 0:
        return fail("invalid_input")
    intrinsic = max(spot - strike, 0.0) if right == "C" else max(strike - spot, 0.0)
    upper = spot if right == "C" else strike
    if price < intrinsic or price >= upper:
        return fail("price_bounds", f"price {price} outside [{intrinsic}, {upper})")
    try:
        iv = solver.solve(
            price=price,
            spot=spot,
            strike=strike,
            years=years,
            rate=rate,
            dividend_yield=dividend_yield,
            right=right,
        )
    except SolverFailureError as exc:
        return fail("no_convergence", str(exc))
    if not _valid_iv(iv):
        return fail("no_convergence", f"solver returned {iv}")
    return IvSolve(iv, None, conv)


# --- ramp history -------------------------------------------------------------


@dataclass(frozen=True)
class PriorEventIv:
    """IV of the rule-selected contract at ``E`` and ``X`` for one earlier event.

    The same contract is used at both ends; ``None`` means a side was unavailable.
    """

    release_date: date
    iv_entry: float | None
    iv_exit: float | None


@dataclass(frozen=True)
class RampHistory:
    status: str  # "ok" | "insufficient_history"
    ramps: tuple[float, ...] = ()  # IV points, oldest first
    positive_count: int | None = None
    median_ramp: float | None = None
    qualifying_events: int = 0


def ramp_history(
    events: Sequence[PriorEventIv],
    *,
    regime_start: date,
    cutoff: date,
    required: int = RAMP_EVENTS,
) -> RampHistory:
    """Ramp over the last ``required`` qualifying in-window events (design 2.6).

    Qualifying means released on or after ``regime_start``, strictly before the
    ``cutoff`` (completed and known), with both IVs available. The ramp is
    ``100 * (iv_exit - iv_entry)`` in IV points. Fewer than ``required`` such events
    is ``insufficient_history``: no count, no median, not scored (EO15).
    """
    pairs: list[tuple[date, float]] = []
    for e in events:
        if not regime_start <= e.release_date < cutoff:
            continue
        if e.iv_entry is None or e.iv_exit is None:
            continue
        if _valid_iv(e.iv_entry) and _valid_iv(e.iv_exit):
            pairs.append((e.release_date, 100.0 * (e.iv_exit - e.iv_entry)))
    qualifying = sorted(pairs)
    if len(qualifying) < required:
        return RampHistory("insufficient_history", qualifying_events=len(qualifying))
    last = qualifying[-required:]
    ramps = tuple(r for _, r in last)
    return RampHistory(
        "ok",
        ramps,
        sum(1 for r in ramps if r > 0),
        statistics.median(ramps),
        len(qualifying),
    )


# --- overlays -----------------------------------------------------------------


def sma(closes: Sequence[float], window: int, offset: int = 0) -> Feature:
    """Simple moving average of the ``window`` closes ending ``offset`` sessions back."""
    end = len(closes) - offset
    if window < 1 or end < window:
        return _unavailable("insufficient_history")
    return Feature(sum(closes[end - window : end]) / window)


def sma_slope(closes: Sequence[float], window: int, sessions: int = SLOPE_SESSIONS) -> Feature:
    """``sma_now / sma_{sessions ago} - 1``."""
    now, then = sma(closes, window), sma(closes, window, sessions)
    if now.value is None or then.value is None or then.value == 0:
        return _unavailable("insufficient_history")
    return Feature(now.value / then.value - 1.0)


def wilder_atr(
    highs: Sequence[float],
    lows: Sequence[float],
    closes: Sequence[float],
    window: int = ATR_WINDOW,
) -> Feature:
    """Wilder average true range (Wilder, *New Concepts in Technical Trading Systems*).

    ``TR_t = max(H-L, |H-C_{t-1}|, |L-C_{t-1}|)``; the first ATR is the mean of the
    first ``window`` true ranges and then ``ATR_t = (ATR_{t-1}(n-1) + TR_t) / n``.
    Needs ``window + 1`` bars.
    """
    if not (len(highs) == len(lows) == len(closes)):
        raise UsageError("highs, lows and closes must have the same length")
    if window < 1 or len(closes) < window + 1:
        return _unavailable("insufficient_history")
    trs = [
        max(highs[i] - lows[i], abs(highs[i] - closes[i - 1]), abs(lows[i] - closes[i - 1]))
        for i in range(1, len(closes))
    ]
    atr = sum(trs[:window]) / window
    for tr in trs[window:]:
        atr = (atr * (window - 1) + tr) / window
    return Feature(atr)


def high_distance_atr(
    highs: Sequence[float],
    lows: Sequence[float],
    closes: Sequence[float],
    *,
    window: int = IV_HISTORY_SESSIONS,
    atr_window: int = ATR_WINDOW,
) -> Feature:
    """``(trailing_high - close) / ATR`` over ``window`` sessions; unavailable if short."""
    if len(highs) < window:
        return _unavailable("insufficient_history")
    atr = wilder_atr(highs, lows, closes, atr_window)
    if atr.value is None or atr.value <= 0:
        return _unavailable(atr.reason or "zero_atr")
    return Feature((max(highs[-window:]) - closes[-1]) / atr.value)


def low_distance_atr(
    highs: Sequence[float],
    lows: Sequence[float],
    closes: Sequence[float],
    *,
    window: int = IV_HISTORY_SESSIONS,
    atr_window: int = ATR_WINDOW,
) -> Feature:
    """``(close - trailing_low) / ATR`` over ``window`` sessions; unavailable if short."""
    if len(lows) < window:
        return _unavailable("insufficient_history")
    atr = wilder_atr(highs, lows, closes, atr_window)
    if atr.value is None or atr.value <= 0:
        return _unavailable(atr.reason or "zero_atr")
    return Feature((closes[-1] - min(lows[-window:])) / atr.value)


def historical_vol(closes: Sequence[float], window: int) -> Feature:
    """Annualized sample stdev of the last ``window`` log returns.

    ``sqrt(periods) * stdev(ln(C_t / C_{t-1}))`` with ``ddof = 1`` and the daily
    periods per year from conventions; needs ``window + 1`` positive closes.
    """
    if window < 2 or len(closes) < window + 1:
        return _unavailable("insufficient_history")
    tail = closes[-(window + 1) :]
    if any(c <= 0 or not math.isfinite(c) for c in tail):
        return _unavailable("invalid_price")
    rets = [math.log(tail[i] / tail[i - 1]) for i in range(1, len(tail))]
    return Feature(statistics.stdev(rets) * math.sqrt(PERIODS_PER_YEAR["daily"]))


def vix_percentile(
    current: float | None, history: Sequence[float], window: int = IV_HISTORY_SESSIONS
) -> Feature:
    """``100 * count(VIX_hist <= VIX_now) / N`` over the trailing ``window`` sessions."""
    if current is None or not math.isfinite(current):
        return _unavailable("missing_vix")
    tail = list(history[-window:])
    if len(tail) < window:
        return _unavailable("insufficient_history")
    return Feature(100.0 * sum(1 for v in tail if v <= current) / len(tail))


def iv_minus_hv(iv: float | None, hv: Feature) -> Feature:
    """Feature IV less historical vol; unavailable if either side is."""
    if iv is None or not _valid_iv(iv):
        return _unavailable("invalid_iv")
    if hv.value is None:
        return _unavailable(f"hv_{hv.reason}")
    return Feature(iv - hv.value)


def overlay_features(
    highs: Sequence[float],
    lows: Sequence[float],
    closes: Sequence[float],
    *,
    vix_now: float | None,
    vix_history: Sequence[float],
    feature_iv: float | None,
) -> dict[str, Feature]:
    """The recorded overlay set of design 5.1 that needs only price, VIX and IV."""
    out: dict[str, Feature] = {}
    for n in (20, 50, 200):
        out[f"sma_{n}"] = sma(closes, n)
        out[f"sma_{n}_slope_5"] = sma_slope(closes, n)
    out["atr_14"] = wilder_atr(highs, lows, closes)
    out["high_52w_distance_atr"] = high_distance_atr(highs, lows, closes)
    out["low_52w_distance_atr"] = low_distance_atr(highs, lows, closes)
    out["vix_percentile_252"] = vix_percentile(vix_now, vix_history)
    for n in (10, 60):
        hv = historical_vol(closes, n)
        out[f"hv_{n}"] = hv
        out[f"iv_minus_hv_{n}"] = iv_minus_hv(feature_iv, hv)
    return out
