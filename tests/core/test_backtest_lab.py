"""Known answers for the 0030 backtesting harness core.

Every expected number here is computed by hand in the comment beside it, never read back
from the function under test.
"""

from __future__ import annotations

import math
from datetime import date

import numpy as np
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from sobres.core.backtest_lab import bracket_call as bc
from sobres.core.backtest_lab import buy_and_hold as bh
from sobres.core.backtest_lab.harness import kind_of, run, split, verdict
from sobres.core.backtest_lab.optimize import FixedOptimizer, GridOptimizer, RandomOptimizer
from sobres.core.backtest_lab.overfit import deflated_sharpe, expected_max_sharpe, pbo
from sobres.core.backtest_lab.params import parse_strategy_file
from sobres.core.backtest_lab.power import design_effect, icc, n_iid, power_report
from sobres.core.backtest_lab.report import Header, build
from sobres.core.backtest_lab.stats import quantiles, wilson
from sobres.core.backtest_lab.trades import option_trade_pnl
from sobres.core.backtest_lab.view import LookaheadError, PointInTimeView
from sobres.core.errors import UsageError
from sobres.core.options.calendar import nyse_calendar

CAL = nyse_calendar(range(2023, 2028))


def _file(n_params: int = 10, name: str = "bracket-call-v1") -> str:
    params = "\n".join(
        f'[parameters.p{i}]\nkind = "int"\nas_is = 1\nlow = 0\nhigh = 3\n' for i in range(n_params)
    )
    return (
        f'[strategy]\nname = "{name}"\nversion = 1\nkind = "bracket-call"\n'
        'instrument = "option"\ntitle = "t"\ndescription = "d"\n\n' + params
    )


BRACKET_FILE = "\n".join(
    [
        "[strategy]",
        'name = "bracket-call-v1"',
        "version = 1",
        'kind = "bracket-call"',
        'instrument = "option"',
        'title = "0028 bracket"',
        'description = "the daily report trade"',
        "",
    ]
    + [
        line
        for spec in bc.PARAMS
        for line in (
            f"[parameters.{spec.name}]",
            f'kind = "{spec.kind}"',
            f"as_is = {spec.default!r}".replace("'", '"'),
            *(
                [f"choices = {list(spec.choices)!r}".replace("'", '"')]
                if spec.kind == "categorical"
                else [f"low = {spec.low}", f"high = {spec.high}", f"step = {spec.step}"]
            ),
            f'description = "{spec.description}"',
            "",
        )
    ]
)


# --- strategy files -----------------------------------------------------------------


def test_bh6_eleven_parameters_are_refused() -> None:
    """Scenario: BH6 Eleven parameters are refused."""
    with pytest.raises(UsageError, match="at most 10"):
        parse_strategy_file(_file(11))
    ten = parse_strategy_file(_file(10))
    cols = ten.param_columns()
    assert cols["param_1_name"] == "p0" and cols["param_10_name"] == "p9"
    assert cols["param_10_value"] == "1"


def test_bh7_strategy_file_round_trips_with_its_hash() -> None:
    import hashlib

    d = parse_strategy_file(BRACKET_FILE)
    assert d.spec_sha256 == hashlib.sha256(BRACKET_FILE.encode()).hexdigest()
    assert d.as_is()["entry_offset"] == 10 and d.as_is()["leg"] == "bracket"
    assert kind_of(d).name == "bracket-call"


# --- point in time ------------------------------------------------------------------


def test_bh8_read_after_cutoff_raises() -> None:
    """Scenario: BH8 Reading the future raises."""
    view = PointInTimeView(date(2026, 10, 7), {"close": {date(2026, 10, 8): 1.0}})
    with pytest.raises(LookaheadError):
        view.get("close", date(2026, 10, 8))
    assert view.advance(date(2026, 10, 8)).get("close", date(2026, 10, 8)) == 1.0


def _sessions(reaction: date) -> tuple[date, ...]:
    return tuple(CAL.session_before(reaction, k) for k in range(11, 0, -1))


def _event(prices: dict[date, tuple[float, float]] | None = None, **kw: object) -> bc.BracketEvent:
    reaction = date(2026, 10, 22)  # BO release on a session: the reaction session itself
    sessions = _sessions(reaction)
    if prices is None:
        prices = {d: (6.00 + 0.1 * i, 6.20 + 0.1 * i) for i, d in enumerate(sessions)}
    quotes = {d: bc.Quote(b, a) for d, (b, a) in prices.items()}
    legs = (
        bc.Leg("ITM", "X-ITM", 95.0, quotes),
        bc.Leg("OTM", "X-OTM", 105.0, {d: bc.Quote(b / 2, a / 2) for d, (b, a) in prices.items()}),
    )
    fields: dict[str, object] = {
        "event_id": "X-2026Q4",
        "ticker": "X",
        "release": reaction,
        "season": "2026Q4",
        "reaction": reaction,
        "sessions": sessions,
        "closes": {d: 100.0 for d in sessions},
        "legs": legs,
        "expiry": date(2026, 11, 20),
        "years": {d: (len(sessions) - i + 20) / 252 for i, d in enumerate(sessions)},
        "rate": 0.04,
        "median_ramp": 2.0,
    }
    fields.update(kw)
    return bc.BracketEvent(**fields)  # type: ignore[arg-type]


def _as_is(**changes: object) -> dict[str, object]:
    p: dict[str, object] = {s.name: s.default for s in bc.PARAMS}
    p.update(changes)
    return p


def test_bh13_as_is_matches_the_0028_report_dates() -> None:
    """Scenario: BH13 As-is dates match the 0028 report."""
    out = bc.simulate(_event(), _as_is())  # type: ignore[arg-type]
    itm = next(t for t in out.trades if t.leg == "ITM")
    assert itm.cutoff == date(2026, 10, 7)  # the 0028 report date, 11 sessions before 10-22
    assert itm.entry_date == date(2026, 10, 8)
    assert itm.exit_date == date(2026, 10, 21)
    assert itm.target_price is not None and itm.target_price > 0


def test_bh10_fill_is_never_on_the_cutoff_session() -> None:
    """Scenario: BH10 Fills follow the cutoff."""
    for k in range(6, 11):
        out = bc.simulate(_event(), _as_is(entry_offset=k))  # type: ignore[arg-type]
        for t in out.trades:
            assert t.entry_date is not None and t.entry_date > t.cutoff


@settings(max_examples=40, deadline=None)
@given(st.lists(st.floats(0.05, 50.0), min_size=10, max_size=10))
def test_bh9_perturbing_post_cutoff_data_changes_no_decision(noise: list[float]) -> None:
    """Scenario: BH9 Post-cutoff data cannot move a decision."""
    base = _event()
    sessions = base.sessions
    # the entry decision for entry_offset 10 is made at the cutoff sessions[0]
    changed = {d: (n, n + 0.05) for d, n in zip(sessions[1:], noise, strict=True)}
    original = {sessions[0]: (2.00, 2.10)}
    params = _as_is(max_rel_spread="0.10")
    a = bc.simulate(_event({**original, **{d: (2.0, 2.1) for d in sessions[1:]}}), params)  # type: ignore[arg-type]
    b = bc.simulate(_event({**original, **changed}), params)  # type: ignore[arg-type]
    decided = lambda o: [(t.leg, t.status == "excluded", t.reason) for t in o.trades]  # noqa: E731
    # entering or skipping is decided from cutoff data only: identical either way
    assert [x[:2] for x in decided(a)] == [x[:2] for x in decided(b)]


def test_bh11_known_answer_two_trade_ledger() -> None:
    # 0018 OB1 per contract: ask 2.40 in, bid 3.10 out, $0.65 a side
    pnl, fees, debit = option_trade_pnl(2.40, 3.10)
    assert math.isclose(pnl, 68.70) and math.isclose(fees, 1.30)
    assert math.isclose(debit, 240.65) and math.isclose(pnl / debit, 0.285477, rel_tol=1e-5)


def test_bh14_bracket_event_return_is_debit_weighted() -> None:
    sessions = _sessions(date(2026, 10, 22))
    flat = {d: (2.00, 2.10) for d in sessions}
    flat[sessions[-1]] = (3.10, 3.20)  # exit at S-1
    out = bc.simulate(_event(flat), _as_is())  # type: ignore[arg-type]
    # ITM: in 2.10 out 3.10 -> 100 - 1.30 = 98.70 on 210.65
    # OTM: in 1.05 out 1.55 -> 50 - 1.30 = 48.70 on 105.65
    assert out.status == "resolved"
    assert math.isclose(out.net_pnl or 0, 98.70 + 48.70)
    assert math.isclose(out.return_on_debit or 0, (98.70 + 48.70) / (210.65 + 105.65))


def test_take_profit_and_stop_are_close_evaluated() -> None:
    sessions = _sessions(date(2026, 10, 22))
    path = {d: (2.00, 2.10) for d in sessions}
    path[sessions[3]] = (0.90, 1.00)  # bid 0.90 <= 0.70 * 2.10 = 1.47: the stop is seen here
    path[sessions[4]] = (0.80, 0.90)  # ... and fills at the next close, never the same one
    out = bc.simulate(_event(path), _as_is(leg="itm", stop_loss="-30%"))  # type: ignore[arg-type]
    t = out.trades[0]
    assert t.exit_rule == "stop" and t.exit_date == sessions[4] and t.exit_price == 0.80


def test_as_is_keeps_negative_ramps_like_the_daily_report() -> None:
    out = bc.simulate(_event(median_ramp=-1.5), _as_is())  # type: ignore[arg-type]
    assert out.status == "resolved"
    gated = bc.simulate(_event(median_ramp=-1.5), _as_is(min_ramp_points="0.0"))  # type: ignore[arg-type]
    assert gated.reason == "ramp_below_minimum"


def test_dividend_and_history_exclusions() -> None:
    assert bc.simulate(_event(dividend_in_window=True), _as_is()).reason == "dividend"  # type: ignore[arg-type]
    assert bc.simulate(_event(dividend_in_window=None), _as_is()).reason == (  # type: ignore[arg-type]
        "dividend_data_unavailable"
    )
    assert (
        bc.simulate(_event(dividend_in_window=True), _as_is(dividend_policy="include")).status  # type: ignore[arg-type]
        == "resolved"
    )
    assert bc.simulate(_event(median_ramp=None), _as_is()).reason == "insufficient_history"  # type: ignore[arg-type]


def test_bh16_buy_and_hold_known_answer() -> None:
    """Scenario: BH16 Buy and hold known answer."""
    days = (date(2026, 1, 2), date(2026, 1, 5), date(2026, 1, 6))
    event = bh.EquityEvent("E", "E", "2026Q1", days[0], days, {days[1]: 100.0, days[2]: 110.0})
    out = bh.simulate(event, {"hold_sessions": 1, "shares": 10, "commission": 0.0})
    assert out.status == "resolved"
    assert math.isclose(out.net_pnl or 0, 100.0) and math.isclose(out.return_on_debit or 0, 0.10)


# --- statistics ---------------------------------------------------------------------


def test_bh17_quantiles_known_answer() -> None:
    """Scenario: BH17 Quantiles known answer."""
    q = quantiles([-0.5, -0.2, 0.0, 0.1, 0.4, 1.2], (0.25, 0.5, 0.75))
    # type 7: h = 5p; p25 h=1.25 -> -0.2 + 0.25*0.2; p50 h=2.5 -> 0.05; p75 h=3.75 -> 0.325
    assert math.isclose(q["p25"], -0.15) and math.isclose(q["p50"], 0.05)
    assert math.isclose(q["p75"], 0.325)


def test_bh18_wilson_interval_known_answer() -> None:
    # 7 of 10, z = 1.96: centre 0.7 + 3.8416/20 = 0.89208; half 1.96*sqrt(0.021 + 0.009604)
    # = 0.34289; denominator 1.38416 -> (0.3968, 0.8922)
    lo, hi = wilson(7, 10)
    assert math.isclose(lo, 0.3968, abs_tol=1e-3) and math.isclose(hi, 0.8922, abs_tol=1e-3)


def test_bh20_n_required_1212_and_3018() -> None:
    """Scenario: BH20 Power known answer."""
    assert math.ceil(n_iid(0.70, 0.05)) == 1212  # (2.4865 * 14)^2 = 1211.8
    assert math.isclose(design_effect(150, 0.01), 2.49)
    rep = power_report(0.70, 0.01, 150, 1000)
    assert rep.required(0.05) == 3018 and rep.underpowered()


def test_bh21_icc_estimator_known_answer() -> None:
    # two groups of two: {0, 2} and {4, 6}; grand 3; SSB = 2*1 + 2*1... means 1 and 5:
    # SSB = 2*(1-3)^2 + 2*(5-3)^2 = 16, MSB = 16; SSW = 2 + 2 = 4, MSW = 4/2 = 2;
    # m0 = (4 - 8/4) / 1 = 2; rho = (16 - 2) / (16 + 2) = 0.7778
    assert math.isclose(icc({"a": [0, 2], "b": [4, 6]}), 14 / 18)
    assert icc({"a": [1, 2], "b": [1, 2]}) == 0.0


def test_bh22_dsr_bailey_lopez_de_prado_example() -> None:
    sr0 = expected_max_sharpe(100, 0.5 / 250)
    assert math.isclose(sr0, 0.1132, abs_tol=5e-4)
    dsr = deflated_sharpe(2.5 / math.sqrt(250), sr0, 1250, -3.0, 10.0)
    assert math.isclose(dsr, 0.9004, abs_tol=2e-3)


def test_bh23_pbo_is_high_for_pure_noise_trials() -> None:
    """Scenario: BH23 Noise is caught."""
    rng = np.random.default_rng(1)
    blocks = rng.normal(0, 1, size=(10, 100))
    p, combos = pbo(blocks)
    assert combos == 252 and p >= 0.4
    skilled = blocks.copy()
    skilled[:, 0] += 5.0  # one trial better in every block
    assert pbo(skilled)[0] == 0.0


# --- the run ------------------------------------------------------------------------


def _many(n_seasons: int = 6, per: int = 12) -> list[bc.BracketEvent]:
    out = []
    rng = np.random.default_rng(7)
    for s in range(n_seasons):
        year, q = 2024 + (s // 4), s % 4 + 1
        reaction = CAL.session_after(date(year, 3 * q - 2, 1), 30)
        for i in range(per):
            r = CAL.session_after(reaction, i + 1)
            sessions = _sessions(r)
            drift = rng.normal(0, 0.3)
            prices = {
                d: (max(0.1, 2.0 + drift * j / 10), max(0.15, 2.1 + drift * j / 10))
                for j, d in enumerate(sessions)
            }
            ev = _event(prices, event_id=f"T{s}-{i}", ticker=f"T{i}", release=r, reaction=r,
                        sessions=sessions, closes={d: 100.0 for d in sessions},
                        season=f"{year}Q{q}")  # fmt: skip
            out.append(ev)
    return out


def test_bh24_trial_zero_is_as_is() -> None:
    """Scenario: BH24 Trial zero is the as-is set."""
    d = parse_strategy_file(BRACKET_FILE)
    opt = RandomOptimizer(d.params, d.as_is(), seed=3)
    result = run(d, _many(), opt, trials=5, seed=3, holdout_seasons=1, min_trades=5,
                 resamples=200)  # fmt: skip
    assert result.trials[0].params == d.as_is()
    searched = [t for t in result.trials if t.state != "cost_sensitivity"]
    assert len({tuple(sorted(t.params.items())) for t in searched}) == 5
    assert all(t.params["fill"] == "ask_bid" for t in searched)
    sensitivity = [t for t in result.trials if t.state == "cost_sensitivity"]
    assert {t.params["fill"] for t in sensitivity} == {"mid", "mid_quarter_spread"}


def test_bh25_optimizer_never_sees_holdout_events() -> None:
    """Scenario: BH25 Held-out seasons are invisible to search."""
    d = parse_strategy_file(BRACKET_FILE)
    events = _many()
    parts = split(events, kind_of(d), 2)
    result = run(d, events, GridOptimizer(d.params, d.as_is()), trials=8, seed=1,
                 holdout_seasons=2, min_trades=5, resamples=200)  # fmt: skip
    held = set(parts.holdout_seasons)
    assert len(held) == 2
    for t in result.trials:
        assert not {o.season for o in t.outcomes} & held


def test_bh12_same_inputs_same_seed_same_result() -> None:
    d = parse_strategy_file(BRACKET_FILE)
    a = run(d, _many(), RandomOptimizer(d.params, d.as_is(), 9), trials=4, seed=9,
            holdout_seasons=1, min_trades=5, resamples=300)  # fmt: skip
    b = run(d, _many(), RandomOptimizer(d.params, d.as_is(), 9), trials=4, seed=9,
            holdout_seasons=1, min_trades=5, resamples=300)  # fmt: skip
    head = Header("r", "2026-10-08", ("2024-01-01", "2025-06-30"), "u", (), "f", "v", "g")
    va, vb = verdict(a, None), verdict(b, None)
    assert build(a, head, va) == build(b, head, vb)


def test_bh26_sections_in_order_with_n() -> None:
    """Scenario: BH26 Report sections in order."""
    d = parse_strategy_file(BRACKET_FILE)
    result = run(d, _many(), FixedOptimizer(d.as_is()), trials=1, seed=2, holdout_seasons=1,
                 min_trades=5, resamples=200)  # fmt: skip
    head = Header("r", "2026-10-08", ("a", "b"), "u", (), "f", "v", "g")
    text = build(result, head, verdict(result, None))
    order = ["## 1. Run", "## 2. Verdict", "## 3. Strategy", "## 4. Sample", "## 5. Baseline",
             "## 6. Sample size", "## 7. Search", "## 8. Overfitting", "## 9. Held-out",
             "## 10. Leakage", "## 11. Data caveats"]  # fmt: skip
    positions = [text.index(h) for h in order]
    assert positions == sorted(positions)
    assert "p5 / p25 / p50 / p75 / p95" in text and "(n = resolved)" in text


def test_bh27_verdict_names_each_failing_condition() -> None:
    d = parse_strategy_file(BRACKET_FILE)
    result = run(d, _many(), FixedOptimizer(d.as_is()), trials=1, seed=2, holdout_seasons=1,
                 min_trades=5, resamples=200)  # fmt: skip
    v = verdict(result, None)
    assert v.label == "research/inconclusive"
    assert "held-out seasons not opened" in v.failing
    assert any(f.startswith("underpowered") for f in v.failing)


def test_max_drawdown_is_in_dollars() -> None:
    from sobres.core.backtest_lab.stats import max_drawdown

    # cumulative 100, 50, 150, -50: peak 150 to -50 is a 200-dollar fall
    assert max_drawdown([100, -50, 100, -200]) == 200.0
    assert max_drawdown([10, 20]) == 0.0


def test_a_flattering_fill_is_never_the_best_trial() -> None:
    d = parse_strategy_file(BRACKET_FILE)
    opt = RandomOptimizer(d.params, d.as_is(), seed=11)
    result = run(d, _many(n_seasons=12), opt, trials=40, seed=4, holdout_seasons=1, min_trades=5,
                 resamples=200, vary_costs=True)  # fmt: skip
    assert any(t.params["fill"] != "ask_bid" for t in result.trials)
    assert result.best is not None and result.best.params["fill"] == "ask_bid"
