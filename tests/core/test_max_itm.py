"""The max in-the-money call rules (0031). Expected values are the spec's worked examples:
strikes read off a list, spreads counted in cents, and the design 6 levels
(target 6.00, entry 4.00: M = 2.00, take-profit 4.00 + 0.75 * 2.00 = 5.50, stop
0.70 * 4.00 = 2.80)."""

from __future__ import annotations

import pytest

from sobres.core.options.max_itm import (
    decide,
    failed_groups,
    levels,
    max_itm_strike,
    spread_ok,
)


def test_mx3_always_the_highest_itm_strike() -> None:
    """Scenario: MX3 Always the highest in-the-money strike."""
    assert max_itm_strike([95, 100, 102.5, 105], 101.30) == 100
    assert max_itm_strike([100, 101], 100.60) == 100
    assert max_itm_strike([99, 100, 101], 100.00) == 99  # 100 is at the money
    assert max_itm_strike([95, 100], 94.00) is None
    # compared in cents: a 100.004 close is the 100.00 close
    assert max_itm_strike([99, 100], 100.004) == 99


def test_mx4_gate_in_cents() -> None:
    """Scenario: MX4 Gate on the bracket at scan and entry (the pure half)."""
    assert spread_ok(3.10, 3.15)  # exactly 5 cents
    assert not spread_ok(1.20, 1.26)  # 6 cents
    assert not spread_ok(3.30, 3.36)
    assert spread_ok(0.15, 0.20) and spread_ok(2.00, 2.00)
    # binary floating point: 0.29 - 0.24 is 0.04999... and 0.30 - 0.25 is 0.05000...1
    assert spread_ok(0.24, 0.29) and spread_ok(0.25, 0.30)
    assert not spread_ok(0.0, 0.05) and not spread_ok(1.10, 1.05) and not spread_ok(None, 1.0)
    scan = {"Largest ITM": (3.10, 3.15), "Smallest OTM": (1.20, 1.26)}
    assert failed_groups(scan) == ["Smallest OTM"]
    assert failed_groups({"Largest ITM": (3.10, 3.15), "Smallest OTM": None}) == ["Smallest OTM"]
    assert failed_groups({"Largest ITM": (3.30, 3.36), "Smallest OTM": (1.20, 1.25)}) == [
        "Largest ITM"
    ]


def test_mx6_take_profit() -> None:
    """Scenario: MX6 Take profit at 75% of the projected profit."""
    lv = levels(6.00, 4.00)
    assert lv is not None
    assert lv.max_profit == pytest.approx(2.00)
    assert lv.take_profit == pytest.approx(5.50) and lv.stop == pytest.approx(2.80)
    assert decide(lv, 4.30, final_check=False).action == "hold"
    assert decide(lv, 5.10, final_check=False).action == "hold"
    hit = decide(lv, 5.50, final_check=False)
    assert hit.action == "take_profit" and hit.overshoot == pytest.approx(0.0)


def test_mx7_stop_and_overshoot() -> None:
    """Scenario: MX7 Stop at a 30% loss."""
    lv = levels(6.00, 4.00)
    assert lv is not None
    assert decide(lv, 2.80, final_check=False).action == "stop_loss"
    gap = decide(lv, 2.50, final_check=False)
    assert gap.action == "stop_loss" and gap.overshoot == pytest.approx(0.30)


def test_mx8_no_projected_profit() -> None:
    """Scenario: MX8 No projected profit."""
    assert levels(3.90, 4.00) is None
    assert levels(4.00, 4.00) is None  # M = 0 is no projected profit either


def test_mx9_time_exit_on_s_minus_1() -> None:
    """Scenario: MX9 Time exit on S-1."""
    lv = levels(6.00, 4.00)
    assert lv is not None
    assert decide(lv, 4.40, final_check=False).action == "hold"
    assert decide(lv, 4.40, final_check=True).action == "time_exit"
    assert decide(lv, None, final_check=True).action == "time_exit"
    assert decide(lv, None, final_check=False).action == "hold"
    # a level reached at the final check is still named by its level
    assert decide(lv, 5.60, final_check=True).action == "take_profit"
