"""Event ledger, attribution and portfolio layer against hand-computed answers (0018 B3).

Scenarios: OB1 Independently known P&L
Scenarios: OB2 Missing exit or halted position
Scenarios: OB3 Portfolio layer and cost comparisons
Scenarios: OB9 Greeks attribution of event P&L
Scenarios: EO6 Whole-contract sizing under the per-name cap
Scenarios: EO7 Cap validation and cash accounting
Scenarios: EO18 Kelly never raises the cap and never sizes real money
"""

from __future__ import annotations

from dataclasses import replace
from datetime import date

import pytest

from sobres.core.errors import UsageError
from sobres.core.options.backtest import (
    AttributionRow,
    StraddleTrade,
    Trade,
    attribute_gross,
    compare_straddle_to_call,
    event_result,
    run_portfolio,
    straddle_event_result,
    summarize_events,
    vega_share_summary,
)
from sobres.core.options.sizing import resolve_sleeve

D1, D2, D3 = date(2026, 1, 5), date(2026, 1, 6), date(2026, 1, 7)


def _trade(event_id: str = "E1", **kw: object) -> Trade:
    base = {
        "event_id": event_id,
        "entry_date": D1,
        "entry_bid": 2.35,
        "entry_ask": 2.40,
        "scheduled_exit": D3,
        "exit_bid": 3.10,
        "exit_ask": 3.15,
    }
    base.update(kw)
    return Trade(**base)  # type: ignore[arg-type]


def test_ob1_independently_known_pnl() -> None:
    """OB1 Independently known P&L: two calls, ask 2.40 in, bid 3.10 out."""
    r = event_result(_trade(), quantity=2)
    assert r.gross == pytest.approx(140.00)
    assert r.fees == pytest.approx(2.60)
    assert r.net == pytest.approx(137.40)
    assert r.debit == pytest.approx(481.30)
    assert r.return_on_debit == pytest.approx(
        0.2855, abs=5e-5
    )  # the spec quotes this answer to 4 decimals
    stress = event_result(_trade(), quantity=2, variant="half_spread")
    assert stress.net == pytest.approx(127.40)
    mid = event_result(_trade(), quantity=2, variant="midpoint")
    # entry mid 2.375, exit mid 3.125: 2*100*0.75 - 2.60
    assert mid.net == pytest.approx(147.40)


def test_ob2_missing_exit_or_halted_position() -> None:
    """OB2 Missing exit or halted position: kept, bounded, never promotable."""
    ok = event_result(_trade("A"))
    gone = event_result(_trade("B", exit_bid=None, exit_ask=None))
    halt = event_result(_trade("C", breach="halt"))
    assert (gone.status, halt.status) == ("unresolved", "breached")
    assert gone.net is None and not gone.promotable
    assert gone.downside_bound_net == pytest.approx(-240.65)
    s = summarize_events([ok, gone, halt])
    assert s.n_unresolved == 1 and s.n_breached == 1
    assert s.promotable_ids == ("A",)
    assert s.net == pytest.approx(68.70)  # 100*0.70 - 1.30
    assert s.adverse_bound_net == pytest.approx(68.70 - 240.65 - 240.65)


def test_ob9_attribution() -> None:
    """OB9 Greeks attribution of event P&L: vega 0.33, delta 0.78, theta -0.36."""
    a = attribute_gross(
        vega=0.11,
        delta=0.52,
        theta=-0.06,
        gamma=0.04,
        d_iv_points=3,
        d_underlying=1.50,
        sessions=6,
        observed_gross=1.02,
    )
    assert (a.vega, a.delta, a.theta) == pytest.approx((0.33, 0.78, -0.36))
    assert a.gamma == pytest.approx(0.045)
    assert a.residual == pytest.approx(0.225)
    assert a.explained + a.residual == pytest.approx(1.02)


def test_ob9_vega_share_and_directional_label() -> None:
    """OB9: vega share of net by season; mostly-delta profit is labelled directional."""
    rows = [
        AttributionRow("S1", vega_pnl=40.0, delta_pnl=20.0, net_pnl=100.0),
        AttributionRow("S1", vega_pnl=10.0, delta_pnl=30.0, net_pnl=50.0),
        AttributionRow("S2", vega_pnl=5.0, delta_pnl=90.0, net_pnl=100.0),
        AttributionRow("S3", vega_pnl=5.0, delta_pnl=-9.0, net_pnl=-20.0),
    ]
    out = vega_share_summary(rows)
    assert out["S1"].vega_share == pytest.approx(50 / 150)
    assert out["S1"].label is None
    assert out["S2"].delta_share == pytest.approx(0.9)
    assert out["S2"].label == "directional"
    assert out["S3"].vega_share is None and out["S3"].label == "no_positive_net"
    assert out["all"].vega_share == pytest.approx(60 / 230)


def test_eo6_whole_contract_sizing_under_cap() -> None:
    """EO6 Whole-contract sizing under the per-name cap: $220.65 then cap_exceeded."""
    a = _trade("A", entry_bid=2.10, entry_ask=2.20, score=2.0)
    b = _trade("B", entry_bid=3.00, entry_ask=3.10, score=1.0)
    r = run_portfolio([a, b], sleeve=5000.0, per_name_cap=0.05)
    first, second = r.positions
    assert (first.status, first.contracts) == ("sized", 1)
    assert first.committed == pytest.approx(220.65)
    assert (second.status, second.contracts) == ("cap_exceeded", 0)
    assert r.unaffordable == 1
    assert r.sleeve == 5000.0 and r.paper_only


def test_eo7_cap_validation_and_cash_accounting() -> None:
    """EO7 Cap validation and cash accounting: 12% refused, date-then-score, no double spend."""
    with pytest.raises(UsageError, match="10%"):
        run_portfolio([_trade()], sleeve=5000.0, per_name_cap=0.12)
    assert resolve_sleeve() == pytest.approx(5000.0)
    assert resolve_sleeve(sleeve_usd=300.0) == pytest.approx(300.0)
    with pytest.raises(UsageError):
        resolve_sleeve(sleeve=0.05, sleeve_usd=300.0)
    with pytest.raises(UsageError):
        resolve_sleeve(sleeve=0.30)
    # 9 fillers at $99.65 each leave $103.15 of the $1,000 sleeve; only one of the
    # two contested $99.65 events fits, and the higher score gets it.
    fill = [
        _trade(f"F{i}", entry_bid=0.95, entry_ask=0.99, score=10.0, exit_bid=None) for i in range(9)
    ]
    hi = _trade("HI", entry_bid=0.95, entry_ask=0.99, score=5.0, exit_bid=None)
    lo = _trade("LO", entry_bid=0.95, entry_ask=0.99, score=4.0, exit_bid=None)
    r = run_portfolio([lo, *fill, hi], sleeve=1000.0, per_name_cap=0.10)
    by_id = {p.event_id: p for p in r.positions}
    assert by_id["HI"].status == "sized"
    assert by_id["LO"].status == "insufficient_cash"
    assert r.final_cash == pytest.approx(1000 - 10 * 99.65)
    assert [p.event_id for p in r.positions][-2:] == ["HI", "LO"]


def test_eo7_losses_reduce_reusable_cash() -> None:
    """EO7: an exited loss reduces reusable cash rather than resetting the sleeve."""
    t = _trade("L", entry_bid=2.10, entry_ask=2.20, exit_bid=1.00, exit_ask=1.10)
    r = run_portfolio([t], sleeve=5000.0)
    # 5000 - 220.65 + (100 - 0.65)
    assert r.final_cash == pytest.approx(4878.70)
    assert r.positions[0].net == pytest.approx(-121.30)


def test_ob3_drawdown_on_bids_and_variants() -> None:
    """OB3 Portfolio layer and cost comparisons: drawdown marks open calls at bids."""
    marks = {D1: 2.10, D2: 1.00}
    t = _trade(
        "M", entry_bid=2.10, entry_ask=2.20, exit_bid=1.50, exit_ask=1.60, marks=marks, score=1.0
    )
    r = run_portfolio([t], sleeve=5000.0)
    # day 2: 5000 - 220.65 + (100 - 0.65) = 4878.70, drawdown 121.30 from the 5000 start
    assert r.max_drawdown_usd == pytest.approx(121.30)
    assert r.max_drawdown == pytest.approx(121.30 / 5000.0)
    assert r.ending_equity == pytest.approx(4928.70)  # 5000 - 220.65 + 149.35
    nets = {
        v: run_portfolio([t], sleeve=5000.0, variant=v).positions[0].net
        for v in ("midpoint", "ask_bid", "half_spread")
    }
    assert nets["midpoint"] is not None and nets["ask_bid"] is not None
    assert nets["half_spread"] is not None
    assert nets["midpoint"] > nets["ask_bid"] > nets["half_spread"]
    assert nets["ask_bid"] == pytest.approx(-71.30)  # 100*(1.50-2.20) - 1.30


def test_ob3_unresolved_adverse_bound() -> None:
    """OB3: an unresolved position is zeroed on the adverse curve, kept on the base one."""
    t = _trade("U", entry_bid=2.10, entry_ask=2.20, exit_bid=None, exit_ask=None, marks={D2: 2.00})
    r = run_portfolio([t], sleeve=5000.0)
    assert r.unresolved == 1 and r.breached == 0
    assert r.adverse_bound_loss == pytest.approx(220.65)
    assert r.ending_equity == pytest.approx(5000 - 220.65 + 199.35)
    assert r.adverse_ending_equity == pytest.approx(5000 - 220.65)
    assert r.adverse_max_drawdown == pytest.approx(220.65 / 5000.0)
    h = replace(t, event_id="H", breach="halt")
    assert run_portfolio([h], sleeve=5000.0).breached == 1


def test_eo18_kelly_never_raises_cap_or_cash() -> None:
    """EO18 Kelly never raises the cap and never sizes real money."""
    cheap = _trade("K", entry_bid=0.55, entry_ask=0.60, prior_returns=(0.9, 0.9, 0.9, -0.05))
    # p = 4/6, b = 0.9/0.05 = 18, f* = 0.6667 - 0.3333/18 = 0.6481; applied 0.25 -> 0.162
    r = run_portfolio([cheap], sleeve=5000.0, sizing="kelly", kelly_fraction=0.25)
    pos = r.positions[0]
    assert pos.budget == pytest.approx(250.0)  # cap binds, not 0.162 * 5000 = 810
    assert pos.contracts == 4  # floor(250 / 60.65)
    fixed = run_portfolio([cheap], sleeve=5000.0, sizing="fixed-cap")
    assert fixed.positions[0].contracts == 4
    assert r.paper_only and "paper" in r.note


def _straddle(event_id: str = "S1", **put_kw: object) -> StraddleTrade:
    """Asks 6+6 in, bids 7+6 out; every leg-side spread is 0.20."""
    common = {"event_id": event_id, "entry_date": D1, "scheduled_exit": D3}
    call = Trade(entry_bid=5.80, entry_ask=6.00, exit_bid=7.00, exit_ask=7.20, **common)  # type: ignore[arg-type]
    put_args: dict[str, object] = {
        **common,
        "entry_bid": 5.80,
        "entry_ask": 6.00,
        "exit_bid": 6.00,
        "exit_ask": 6.20,
    }
    put_args.update(put_kw)
    return StraddleTrade(call, Trade(**put_args))  # type: ignore[arg-type]


def test_straddle_variant() -> None:
    """Straddle variant: asks 6+6, bids 7+6, two pairs, $194.80 net and $114.80 stressed."""
    base = straddle_event_result(_straddle(), quantity=2)
    assert base.gross == pytest.approx(200.00)
    assert base.fees == pytest.approx(5.20)
    assert base.net == pytest.approx(194.80)
    assert base.debit == pytest.approx(2 * 100 * 12 + 5.20 / 2)  # entry fees only: 2.60
    stress = straddle_event_result(_straddle(), quantity=2, variant="half_spread")
    assert stress.net == pytest.approx(114.80)
    assert stress.fees == pytest.approx(5.20)  # spread is not charged as a fee, nor twice


def test_straddle_missing_leg_exit_is_unresolved() -> None:
    r = straddle_event_result(_straddle(exit_bid=None, exit_ask=None), quantity=2)
    assert r.status == "unresolved"
    assert r.net is None
    assert not r.promotable
    assert r.downside_bound_net == pytest.approx(-r.debit)


def test_straddle_compares_on_shared_events_only() -> None:
    calls = [event_result(_trade("A")), event_result(_trade("B"))]
    straddles = [straddle_event_result(_straddle("B")), straddle_event_result(_straddle("C"))]
    cmp = compare_straddle_to_call(calls, straddles)
    assert cmp.event_ids == ("B",)
    assert cmp.call.n_events == 1
    assert cmp.straddle.net == pytest.approx(97.40)


def test_straddle_legs_must_share_an_event() -> None:
    s = _straddle()
    with pytest.raises(UsageError):
        StraddleTrade(s.call, replace(s.put, event_id="other"))
