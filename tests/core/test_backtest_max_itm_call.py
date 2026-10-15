"""``max-itm-call`` v1 replay (0031 MX14, MX15, MX18, MX19).

Expected values are the spec's arithmetic, worked by hand:

- MX15: entry mark 4.00 and a take-profit seen at a mark of 5.50 fill at 4.025 and 5.475;
  per contract ``(5.475 - 4.025) * 100 - 2 * 0.65 = 143.70``. A stop at 2.80 fills at 2.775:
  ``(2.775 - 4.025) * 100 - 1.30 = -126.30``. A 4.025 fill buys 3 contracts (MX18).
- MX18: ``n = ceil(1000 / (100 * fill))`` in cents, so 0.495 -> 21 (1,039.50), 2.475 -> 5,
  2.50 -> 4 (exactly 1,000.00), 4.025 -> 3, 9.975 -> 2 (1,995.00), 10.025 -> 1, 12.00 -> 1.
- MX19: the seven premiums sum to 1,039.50 + 1,237.50 + 1,000 + 1,207.50 + 1,995 + 1,002.50
  + 1,200 = 8,682.00.

The levels are the design 6 example: target 6.00 and entry 4.00 give a take-profit of 5.50
and a stop of 2.80. Dates are October 2026 off the NYSE calendar (the BO release on
Wednesday 10/21 reacts on 10/21; ``S-11``, the report and entry close, is 10/06, ``S-10`` is
10/07 and ``S-1`` 10/20).
"""

from __future__ import annotations

from datetime import date
from typing import Any

import pytest

from sobres.core.backtest_lab import max_itm_call as mx
from sobres.core.backtest_lab.harness import KINDS
from sobres.core.options.calendar import nyse_calendar

CAL = nyse_calendar([2026])
REACTION = date(2026, 10, 21)
SESSIONS = tuple(CAL.session_before(REACTION, k) for k in range(11, 0, -1))
AS_IS: dict[str, Any] = {p.name: p.default for p in mx.PARAMS}


def _event(marks: dict[mx.CheckKey, mx.Mark], **fields: Any) -> mx.MaxItmEvent:
    base: dict[str, Any] = {
        "event_id": "ALFA-2026Q3",
        "ticker": "ALFA",
        "release": REACTION,
        "season": "2026Q4",
        "reaction": REACTION,
        "sessions": SESSIONS,
        "contract_id": "O:ALFA261106C00100000",
        "strike": 100.0,
        "target": 6.00,
        "marks": marks,
    }
    base.update(fields)
    return mx.MaxItmEvent(**base)


def _nbbo(price: float) -> mx.Mark:
    return mx.Mark(price, "nbbo")


def test_sessions_are_s_minus_11_to_s_minus_1() -> None:
    assert SESSIONS[0] == date(2026, 10, 6) and SESSIONS[1] == date(2026, 10, 7)
    assert SESSIONS[-1] == date(2026, 10, 20) and len(SESSIONS) == 11
    assert KINDS[mx.NAME].honest == (("fill", "half_spread"),)


def test_mx14_mid_last_daily() -> None:
    """Scenario: MX14 Mid, last, daily (D13: the entry is the report's close)."""
    s11, s10 = date(2026, 10, 6), date(2026, 10, 7)
    entry = mx.mark_of(3.95, 4.05, "close")  # the report day's closing NBBO
    assert (entry.price, entry.source) == (pytest.approx(4.00), "close")
    bar = mx.mark_of(4.30, 4.30, "last_trade")  # only a trade before 15:00: a last trade
    assert (bar.price, bar.source) == (4.30, "last_trade")
    marks = {(s11, "close"): entry, (s10, "15:00"): bar}  # no price at S-10 12:00
    keys = mx.checks(_event(marks), s11)
    assert keys[:3] == [(s11, "close"), (s10, "12:00"), (s10, "15:00")]
    assert keys[-1] == (date(2026, 10, 20), "15:00") and len(keys) == 21
    marks[(date(2026, 10, 20), "15:00")] = _nbbo(4.40)  # the time exit has a price
    out = mx.simulate(_event(marks), AS_IS)
    [trade] = out.trades
    assert out.status == "resolved" and trade.exit_rule == "time_exit"
    assert trade.entry_date == s11
    assert trade.reason == "skipped 18 checks with no price"  # all but S-10 15:00 and S-1 15:00
    assert trade.leg == "ITM:intraday"
    daily = _event({(d, "close"): _nbbo(4.00) for d in SESSIONS}, price_basis="daily_close")
    assert mx.checks(daily, s11) == [(d, "close") for d in SESSIONS]
    [dtrade] = mx.simulate(daily, AS_IS).trades
    assert dtrade.leg == "ITM:daily_close" and dtrade.entry_date == s11


def test_mx15_known_answer_trade() -> None:
    """Scenario: MX15 Known-answer trade."""
    s11, s10 = date(2026, 10, 6), date(2026, 10, 7)
    take = {(s11, "close"): _nbbo(4.00), (s10, "12:00"): _nbbo(4.30), (s10, "15:00"): _nbbo(5.50)}
    out = mx.simulate(_event(take), AS_IS)
    [trade] = out.trades
    assert trade.exit_rule == "take_profit" and trade.exit_date == s10
    assert trade.entry_price == pytest.approx(4.025) and trade.exit_price == pytest.approx(5.475)
    n = round(trade.fees / 1.30)
    assert n == 3 and trade.net_pnl == pytest.approx(3 * 143.70)
    assert trade.net_pnl / n == pytest.approx(143.70)
    stop = {(s11, "close"): _nbbo(4.00), (s10, "12:00"): _nbbo(2.80)}
    [stopped] = mx.simulate(_event(stop), AS_IS).trades
    assert stopped.exit_rule == "stop_loss" and stopped.exit_price == pytest.approx(2.775)
    assert stopped.net_pnl / 3 == pytest.approx(-126.30)
    raw = mx.simulate(_event(take), {**AS_IS, "fill": "mid_raw"}).trades[0]
    assert raw.entry_price == 4.00 and raw.exit_price == 5.50  # the labelled sensitivity


def test_mx8_no_projected_profit_is_not_entered() -> None:
    s11 = date(2026, 10, 6)
    out = mx.simulate(_event({(s11, "close"): _nbbo(4.00)}, target=3.90), AS_IS)
    assert (out.status, out.reason) == ("excluded", "no_projected_profit")


def test_mx18_fewest_contracts_reaching_1000() -> None:
    """Scenario: MX18 Fewest contracts reaching $1,000."""
    fills = [0.495, 2.475, 2.50, 4.025, 9.975, 10.025, 12.00]
    assert [mx.contracts_for(f) for f in fills] == [21, 5, 4, 3, 2, 1, 1]
    premiums = [round(100 * n * f, 2) for n, f in zip([21, 5, 4, 3, 2, 1, 1], fills, strict=True)]
    assert premiums == [1039.50, 1237.50, 1000.00, 1207.50, 1995.00, 1002.50, 1200.00]
    with pytest.raises(ValueError):
        mx.contracts_for(0.0)


def test_mx19_totals_over_unequal_premiums() -> None:
    """Scenario: MX19 Totals over unequal premiums: the MX18 fills replayed, each held from
    the S-11 close to its time exit at a mark 0.10 above its entry mark."""
    fills = [0.495, 2.475, 2.50, 4.025, 9.975, 10.025, 12.00]
    s11, last = date(2026, 10, 6), (date(2026, 10, 20), "15:00")
    outcomes = []
    for i, fill in enumerate(fills):
        entry = fill - mx.HALF_SPREAD
        marks = {(s11, "close"): _nbbo(entry), last: _nbbo(entry + 0.10)}
        e = _event(marks, event_id=f"E{i}", target=entry + 10.0)
        outcomes.append(mx.simulate(e, AS_IS))
    summary = mx.sized_trades(outcomes)
    assert len(summary.trades) == 7
    assert summary.total_premium == pytest.approx(8682.00)
    assert summary.premium_weighted_return == pytest.approx(summary.total_pnl / 8682.00)
    assert summary.peak_open_trades == 7 and summary.peak_premium == pytest.approx(8682.00)
    # each trade: n * (0.10 - 0.05) * 100 - 2 * 0.65 * n = 3.70 * n
    assert summary.total_pnl == pytest.approx(3.70 * (21 + 5 + 4 + 3 + 2 + 1 + 1))
