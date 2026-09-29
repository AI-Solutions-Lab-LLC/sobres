"""Diversifier-sector report against hand-computed betas (0018 B5).

Scenarios: EO16 Sector beta report and naming
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from sobres.core.errors import UsageError
from sobres.core.options.sector import hedge_sector_report

IDX = pd.bdate_range("2025-01-02", periods=40)
# Proxy alternates +1% / -1%, so var and every product below are exact by hand.
PROXY = pd.Series([0.01, -0.01] * 20, index=IDX)


def _sector(scale: float, offset: float = 0.0) -> pd.Series:
    return PROXY * scale + offset


def test_eo16_sector_beta_report_and_naming() -> None:
    """EO16 Sector beta report and naming: every beta positive, all diversifiers."""
    rep = hedge_sector_report(
        {"Utilities": _sector(0.4), "Staples": _sector(0.7), "Energy": _sector(0.2)},
        PROXY,
        window=40,
    )
    # beta of s = k*p against p is exactly k; correlation is 1.
    assert [r.sector for r in rep.rows] == ["Energy", "Utilities", "Staples"]
    assert [r.beta for r in rep.rows] == pytest.approx([0.2, 0.4, 0.7])
    assert all(r.correlation == pytest.approx(1.0) for r in rep.rows)
    assert all(r.n_obs == 40 for r in rep.rows)
    assert all(r.label == "diversifier" for r in rep.rows)
    assert not rep.any_negative
    assert "No sector had a negative beta" in rep.statement
    assert rep.suggested == "Energy"


def test_hedge_word_only_for_negative_beta() -> None:
    rep = hedge_sector_report({"Gold": _sector(-0.3), "Staples": _sector(0.5)}, PROXY, window=40)
    by = {r.sector: r for r in rep.rows}
    assert by["Gold"].beta == pytest.approx(-0.3)
    assert by["Gold"].correlation == pytest.approx(-1.0)
    assert by["Gold"].label == "hedge"
    assert by["Staples"].label == "diversifier"
    assert rep.any_negative
    assert rep.statement.startswith("1 of 2 sectors had a negative beta")
    assert rep.rows[0].sector == "Gold"


def test_window_takes_trailing_observations() -> None:
    # First 20 sessions are anti-correlated, the last 20 positively; window=20 sees only the last.
    s = pd.Series(np.r_[-PROXY.to_numpy()[:20], 0.5 * PROXY.to_numpy()[20:]], index=IDX)
    rep = hedge_sector_report({"X": s}, PROXY, window=30)
    assert rep.rows[0].n_obs == 30
    full = hedge_sector_report({"X": s}, PROXY, window=40)
    assert full.rows[0].beta == pytest.approx(-0.25)  # (-1*20 + 0.5*20) / 40
    assert rep.rows[0].beta > full.rows[0].beta


def test_short_history_is_insufficient_not_zero() -> None:
    rep = hedge_sector_report(
        {"Short": _sector(0.5).iloc[:10], "Ok": _sector(0.5)}, PROXY, window=40
    )
    assert [r.sector for r in rep.rows] == ["Ok"]
    assert rep.insufficient == (("Short", 10),)


def test_window_below_minimum_is_a_usage_error() -> None:
    with pytest.raises(UsageError):
        hedge_sector_report({"X": _sector(0.5)}, PROXY, window=10)
