"""Black-Scholes call, its implied volatility and Act/252 time (0028 design 4).

The call is Black and Scholes (1973) with no dividend term (Hull, *Options, Futures, and
Other Derivatives*, ch. 15)::

    c  = S N(d1) - K e^{-rT} N(d2)
    d1 = [ln(S/K) + (r + sigma^2 / 2) T] / (sigma sqrt(T)),   d2 = d1 - sigma sqrt(T)

Listed US equity calls are American. Early exercise of an American call is never optimal
when no dividend is paid before expiry (Merton 1973; Hull section 11.5), so ``c`` is the
American price for exactly those contracts. Every entry point therefore takes
``dividends_before_expiry`` and refuses ``True`` with ``unsupported_exercise`` instead of
pricing a contract the formula does not describe.

Time is Act/252: the count of exchange sessions after the valuation date, up to and
including the expiry, over ``PERIODS_PER_YEAR["daily"]``.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date

from scipy.optimize import brentq

from sobres.core.conventions import PERIODS_PER_YEAR
from sobres.core.options.calendar import SessionCalendar
from sobres.core.options.features import SolverFailureError

VOL_MIN = 1e-4
VOL_MAX = 5.0
"""The bracket the inversion searches: 0.01% to 500% annualized volatility."""
PRICE_TOLERANCE = 1e-8
"""The inversion stops when the repriced call is within this many dollars of the target."""
UNSUPPORTED_EXERCISE = "unsupported_exercise"
PRICE_BOUNDS = "price_bounds"
INVALID_INPUT = "invalid_input"


@dataclass(frozen=True)
class Priced:
    """A price or a volatility, or the named reason there is none."""

    value: float | None
    reason: str | None = None


def year_fraction(calendar: SessionCalendar, start: date, expiry: date) -> float:
    """Act/252 time: sessions ``s`` with ``start < s <= expiry`` over sessions per year."""
    return calendar.sessions_between(start, expiry) / PERIODS_PER_YEAR["daily"]


def continuous_rate(annual_yield: float) -> float:
    """``ln(1 + y)``: an annual simple yield as a continuously compounded rate."""
    return math.log1p(annual_yield)


def _norm_cdf(x: float) -> float:
    return 0.5 * math.erfc(-x / math.sqrt(2.0))


def _discount(r: float, years: float) -> float:
    """``e^{-rT}``, the continuously compounded discount factor."""
    return math.exp(-years * r)


def _call(spot: float, strike: float, years: float, rate: float, vol: float) -> float:
    root = vol * math.sqrt(years)
    d1 = (math.log(spot / strike) + (rate + 0.5 * vol * vol) * years) / root
    d2 = d1 - root
    return spot * _norm_cdf(d1) - strike * _discount(rate, years) * _norm_cdf(d2)


def _valid(*values: float) -> bool:
    return all(math.isfinite(v) for v in values)


def bs_call(
    spot: float,
    strike: float,
    years: float,
    rate: float,
    vol: float,
    *,
    dividends_before_expiry: bool = False,
) -> Priced:
    """The Black-Scholes call value, or why it is not the American price."""
    if dividends_before_expiry:
        return Priced(None, UNSUPPORTED_EXERCISE)
    if not _valid(spot, strike, years, rate, vol) or min(spot, strike, years, vol) <= 0:
        return Priced(None, INVALID_INPUT)
    return Priced(_call(spot, strike, years, rate, vol))


def implied_vol(
    price: float,
    spot: float,
    strike: float,
    years: float,
    rate: float,
    *,
    dividends_before_expiry: bool = False,
) -> Priced:
    """The volatility at which :func:`bs_call` equals ``price``, by bracketed Brent.

    The search runs over ``[VOL_MIN, VOL_MAX]``. A price at or below the lower bound
    ``S - K e^{-rT}`` (and zero), or at or above ``S``, has no solution in any volatility
    and is ``price_bounds``; so is one outside the bracket's prices.
    """
    if dividends_before_expiry:
        return Priced(None, UNSUPPORTED_EXERCISE)
    if not _valid(price, spot, strike, years, rate) or min(price, spot, strike, years) <= 0:
        return Priced(None, INVALID_INPUT)
    lower = max(spot - strike * _discount(rate, years), 0.0)
    if price <= lower or price >= spot:
        return Priced(None, PRICE_BOUNDS)
    low = _call(spot, strike, years, rate, VOL_MIN) - price
    high = _call(spot, strike, years, rate, VOL_MAX) - price
    if low > 0 or high < 0:
        return Priced(None, PRICE_BOUNDS)
    if low == 0:
        return Priced(VOL_MIN)
    vol = float(
        brentq(
            lambda s: _call(spot, strike, years, rate, s) - price,
            VOL_MIN,
            VOL_MAX,
            xtol=1e-14,
            rtol=1e-12,
            maxiter=200,
        )
    )
    if abs(_call(spot, strike, years, rate, vol) - price) > PRICE_TOLERANCE:
        return Priced(None, PRICE_BOUNDS)
    return Priced(vol)


class BlackScholesNoDividendSolver:
    """An ``AmericanIvSolver`` for calls with no dividend before expiry (Merton 1973).

    It refuses a put and any dividend yield rather than return a European number under
    an American name.
    """

    convention = "black-scholes-no-dividend-act252"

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
    ) -> float:
        if right != "C" or dividend_yield != 0:
            raise SolverFailureError(UNSUPPORTED_EXERCISE)
        found = implied_vol(price, spot, strike, years, rate)
        if found.value is None:
            raise SolverFailureError(found.reason or PRICE_BOUNDS)
        return found.value
