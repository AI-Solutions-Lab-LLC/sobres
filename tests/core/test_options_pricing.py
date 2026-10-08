"""Black-Scholes call, its inversion and Act/252 time for the scan report (0028 design 4).

Known answers: Hull, *Options, Futures, and Other Derivatives*, ch. 15 (S=42, K=40,
r=10%, sigma=20%, T=0.5 gives 4.7594), and the closed form for the continuous rate.
"""

from __future__ import annotations

import math
from datetime import date

import pytest

from sobres.core.conventions import PERIODS_PER_YEAR
from sobres.core.options.calendar import nyse_calendar
from sobres.core.options.features import AmericanIvSolver, solve_iv
from sobres.core.options.pricing import (
    BlackScholesNoDividendSolver,
    bs_call,
    continuous_rate,
    implied_vol,
    year_fraction,
)

CAL = nyse_calendar(range(2025, 2028))
HALF_YEAR_SESSIONS = PERIODS_PER_YEAR["daily"] // 2


def test_sr7_hull_known_answer() -> None:
    """Scenario: SR7 Known answer: Hull's example."""
    start = date(2026, 1, 2)
    expiry = start
    for _ in range(HALF_YEAR_SESSIONS):
        expiry = CAL.session_after(expiry)
    years = year_fraction(CAL, start, expiry)
    assert years == pytest.approx(0.5, abs=1e-15)
    priced = bs_call(42.0, 40.0, years, 0.10, 0.20)
    assert priced.reason is None and priced.value is not None
    assert round(priced.value, 2) == 4.76
    assert priced.value == pytest.approx(4.7594, abs=5e-5)  # Hull prints 4 decimals
    vol = implied_vol(4.7594, 42.0, 40.0, years, 0.10)
    assert vol.value is not None and round(vol.value, 4) == 0.2000


def test_sr9_iv_reproduces_the_mid_and_impossible_prices_are_named() -> None:
    """Scenario: SR9 The IV reproduces the price, and an impossible price is named."""
    spot, strike, years, rate = 101.30, 100.0, 22 / PERIODS_PER_YEAR["daily"], math.log(1.04)
    for mid in (6.20, 1.75, 2.0, 12.0):
        vol = implied_vol(mid, spot, strike, years, rate)
        assert vol.value is not None, mid
        again = bs_call(spot, strike, years, rate, vol.value)
        assert again.value == pytest.approx(mid, abs=1e-6)
    lower = spot - strike * math.exp(-rate * years)
    for impossible in (lower - 0.01, lower, spot, spot + 1.0):
        found = implied_vol(impossible, spot, strike, years, rate)
        assert (found.value, found.reason) == (None, "price_bounds"), impossible


def test_sr24_pricer_refuses_a_dividend_before_expiry() -> None:
    """Scenario: SR24 The pricer refuses a dividend before expiry."""
    flagged = bs_call(42.0, 40.0, 0.5, 0.10, 0.20, dividends_before_expiry=True)
    assert (flagged.value, flagged.reason) == (None, "unsupported_exercise")
    inverted = implied_vol(4.7594, 42.0, 40.0, 0.5, 0.10, dividends_before_expiry=True)
    assert (inverted.value, inverted.reason) == (None, "unsupported_exercise")
    assert bs_call(42.0, 40.0, 0.5, 0.10, 0.20).value == pytest.approx(  # Hull, 4 decimals
        4.7594, abs=5e-5
    )
    # The solver satisfies 0018's AmericanIvSolver honestly: a dividend yield is refused.
    solver: AmericanIvSolver = BlackScholesNoDividendSolver()
    ok = solve_iv(
        solver, price=4.7594, spot=42.0, strike=40.0, years=0.5, rate=0.10, dividend_yield=0.0
    )
    assert ok.iv is not None and round(ok.iv, 4) == 0.2
    refused = solve_iv(
        solver, price=4.7594, spot=42.0, strike=40.0, years=0.5, rate=0.10, dividend_yield=0.01
    )
    assert (refused.iv, refused.reason) == (None, "no_convergence")
    assert "unsupported_exercise" in refused.diagnostic


def test_continuous_rate_from_annual_yield() -> None:
    """r = ln(1 + y): 4.00% simple is 3.9221% continuous (0028 SR8)."""
    assert continuous_rate(0.04) == pytest.approx(0.039221, abs=5e-7)  # SR8 prints 6 places
    assert continuous_rate(0.04) == pytest.approx(math.log(1.04), abs=1e-15)
    assert continuous_rate(0.0) == 0.0


def test_act_252_counts_sessions_after_the_start_through_expiry() -> None:
    """22 sessions from 2026-10-07 to 2026-11-06 and 12 from 2026-10-21 (0028 SR8)."""
    daily = PERIODS_PER_YEAR["daily"]
    assert year_fraction(CAL, date(2026, 10, 7), date(2026, 11, 6)) * daily == pytest.approx(22)
    assert year_fraction(CAL, date(2026, 10, 21), date(2026, 11, 6)) * daily == pytest.approx(12)
    assert year_fraction(CAL, date(2026, 11, 6), date(2026, 11, 6)) == 0.0
