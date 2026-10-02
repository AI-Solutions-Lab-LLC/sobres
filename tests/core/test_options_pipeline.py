"""Event replay glue: rules, version resolution, gates, fills and scan rows (0018 C2a).

Scenarios: OB12 Regime window versus pre-regime training; OB13 Pre-regime training is
opt-in.

Every expected number is worked by hand from the prices written in the fixture below.
One long call, strike 100, 100 multiplier, $0.65 per contract per side:

* entry ask 2.40, exit bid 3.10: gross 100 * 0.70 = 70.00, fees 1.30, net 68.70,
  debit 240.65, return on debit 0.2855 (the design 4.1 known answer at one contract)
* prior ramps 4, 2 and 6 IV points: three positive, median 4
* score: ramp count 3/3 = 1; median ramp 4 over the ramp cap 6 (the 90th percentile of the
  positive prior ramps 2, 4, 6 taken as sorted[floor(0.9 * 3)]) = 2/3; relative spread
  (2.42 - 2.38) / 2.40 = 1/60 so 1 - (1/60)/0.05 = 2/3; the other four components are
  unavailable and score 0: (1 + 2/3 + 2/3) / 7 = 1/3
"""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, date, datetime, timedelta

import pytest

from sobres.core.errors import UsageError
from sobres.core.options.calendar import SessionCalendar, nyse_calendar, release_date, t_minus
from sobres.core.options.evaluation import SplitEvent
from sobres.core.options.models import (
    EarningsEventVersion,
    OptionContract,
    OptionQuote,
    UniverseMember,
)
from sobres.core.options.pipeline import (
    EventInputs,
    Rule,
    assign_blocks,
    check_window,
    evaluate_cell,
    evaluate_event,
    next_session,
    parse_offset,
    parse_spread,
    parse_stop,
    parse_target,
    resolve_version,
    scan_events,
)
from sobres.core.options.strategy import ChainQuote, SessionSnapshot
from sobres.core.options.universe import UniverseConfig

CAL: SessionCalendar = nyse_calendar(range(2024, 2028))
HISTORY = date(2025, 1, 20)
MEMBER = UniverseMember("TST", "Information Technology", 50e9, us_listed=True)
UNIVERSE = UniverseConfig()


def _version(release: date, *, available: datetime | None = None, number: int = 1,
             status: str = "confirmed") -> EarningsEventVersion:  # fmt: skip
    at = datetime(release.year, release.month, release.day, 21, 30, tzinfo=UTC)
    known = available or (at - timedelta(days=40))
    return EarningsEventVersion(
        "TST", f"{release.year}Q{(release.month - 1) // 3 + 1}", number, at, "AMC",
        status, "https://example.test/ir", known, known, known,
    )  # type: ignore[arg-type]  # fmt: skip


def _snapshot(
    day: date, contract: OptionContract, bid: float, ask: float, iv: float, close: float = 100.0
) -> SessionSnapshot:
    stamp = CAL.close_at(day).astimezone(UTC)
    quote = OptionQuote(
        contract.vendor_id, day, bid, ask, 10, 10, close, stamp, stamp + timedelta(hours=8),
        delta=0.5, iv=iv, source="test",
    )  # fmt: skip
    return SessionSnapshot(day, close, (ChainQuote(contract, quote),))


def _event(
    release: date,
    *,
    cutoff: tuple[float, float, float],
    entry: tuple[float, float, float],
    exit_: tuple[float, float, float],
    versions: tuple[EarningsEventVersion, ...] | None = None,
) -> EventInputs:
    """One event with three observed sessions: cutoff (T-11), entry (T-10) and exit (T-1).

    Each triple is ``(bid, ask, iv)``.
    """
    version = _version(release)
    expiry = release + timedelta(days=16)
    contract = OptionContract(f"TST{expiry:%y%m%d}C100", "TST", expiry, "C", 100.0)
    days = {
        t_minus(CAL, version, 11): cutoff,
        t_minus(CAL, version, 10): entry,
        t_minus(CAL, version, 1): exit_,
    }
    snaps = {d: _snapshot(d, contract, *vals) for d, vals in days.items()}
    return EventInputs("TST", version.fiscal_quarter, versions or (version,), MEMBER, snaps)


def _priors() -> list[EventInputs]:
    # ramps: (0.34 - 0.30) * 100 = 4, (0.33 - 0.31) * 100 = 2, (0.38 - 0.32) * 100 = 6
    return [
        _event(date(2025, 5, 7), cutoff=(1.9, 1.95, 0.30), entry=(1.95, 2.00, 0.30),
               exit_=(2.50, 2.55, 0.34)),
        _event(date(2025, 8, 6), cutoff=(1.9, 1.95, 0.31), entry=(1.95, 2.00, 0.31),
               exit_=(1.50, 1.55, 0.33)),
        _event(date(2025, 11, 5), cutoff=(1.9, 1.95, 0.32), entry=(1.95, 2.00, 0.32),
               exit_=(2.60, 2.65, 0.38)),
    ]  # fmt: skip


def _target(**kw: tuple[float, float, float]) -> EventInputs:
    return _event(
        date(2026, 2, 4),
        cutoff=kw.get("cutoff", (2.38, 2.42, 0.34)),
        entry=kw.get("entry", (2.35, 2.40, 0.35)),
        exit_=kw.get("exit_", (3.10, 3.20, 0.40)),
    )


def _run(target: EventInputs, priors: list[EventInputs] | None = None, rule: Rule | None = None):
    everyone = [*(_priors() if priors is None else priors), target]
    rule = rule or Rule()
    by_id = {o.event_id: o for o in evaluate_cell(
        everyone, rule, CAL, universe=UNIVERSE, history_start=HISTORY)}  # fmt: skip
    return by_id[target.event_id]


# --- parsing and windows ---------------------------------------------------------


def test_offsets_and_forms_parse() -> None:
    assert parse_offset("T-10") == 10
    assert parse_stop("-50%") == (0.5, False)
    assert parse_stop("iv_no_expansion") == (None, True)
    assert parse_stop("none") == (None, False)
    assert parse_target("+100%") == 1.0
    assert parse_target("none") is None
    rule = parse_spread("rel_mid0.10")
    assert (rule.kind, rule.value) == ("rel_mid", 0.10)
    for bad in ("10", "T10", "T-", "t-10x"):
        with pytest.raises(UsageError):
            parse_offset(bad)
    with pytest.raises(UsageError):
        parse_stop("-150%")
    with pytest.raises(UsageError):
        parse_target("100%")
    with pytest.raises(UsageError):
        parse_spread("wide")


def test_entry_inside_t15_to_t5_and_exit_after_entry() -> None:
    check_window(15, 1)
    check_window(5, 4)
    for entry, exit_ in ((16, 1), (4, 1), (10, 10), (10, 11), (10, 0)):
        with pytest.raises(UsageError):
            check_window(entry, exit_)


def test_rule_from_grid_cell() -> None:
    cell = {"E": "T-7", "X": "T-2", "stop": "-50%", "target": "+100%", "expiry": "first_after",
            "spread": "abs0.10"}  # fmt: skip
    rule = Rule.from_cell(cell)
    assert (rule.entry_k, rule.exit_k, rule.stop_pct, rule.target_pct) == (7, 2, 0.5, 1.0)
    assert rule.expiry == "first_after" and rule.spread.value == 0.10
    with pytest.raises(UsageError):
        Rule.from_cell({**cell, "expiry": "sometime"})


# --- version resolution ----------------------------------------------------------


def test_version_confirmed_after_the_cutoff_is_not_used() -> None:
    release = date(2026, 2, 4)
    estimate = _version(release, status="estimated")
    entry = t_minus(CAL, estimate, 10)
    cutoff_close = CAL.close_at(CAL.session_before(entry, 1))
    late = _version(release, number=2, available=cutoff_close + timedelta(hours=1))
    assert resolve_version((estimate, late), CAL, 10) == (None, "unconfirmed_at_cutoff")
    early = replace(late, available_at=cutoff_close - timedelta(hours=1))
    chosen, reason = resolve_version((estimate, early), CAL, 10)
    assert reason is None and chosen is not None and chosen.version == 2


# --- one event, by hand ----------------------------------------------------------


def test_event_replays_to_the_hand_worked_ledger_row() -> None:
    out = _run(_target())
    assert out.eligible and out.reasons == ()
    assert out.entry_day == t_minus(CAL, _version(date(2026, 2, 4)), 10)
    assert out.exit_day == t_minus(CAL, _version(date(2026, 2, 4)), 1)
    assert out.entry_ask == 2.40 and out.exit_bid == 3.10 and out.exit_rule == "scheduled"
    assert out.result is not None
    assert out.result.status == "resolved"
    assert out.result.gross == pytest.approx(70.00)
    assert out.result.fees == pytest.approx(1.30)
    assert out.result.net == pytest.approx(68.70)
    assert out.result.debit == pytest.approx(240.65)
    assert out.return_on_debit == pytest.approx(68.70 / 240.65, rel=1e-9)
    assert out.return_on_debit == pytest.approx(0.2855, abs=5e-5)  # 5e-5: four decimals shown


def test_ramp_history_counts_positive_and_median_from_prior_events() -> None:
    out = _run(_target())
    assert out.ramp is not None and out.ramp.status == "ok"
    assert out.ramp.ramps == pytest.approx((4.0, 2.0, 6.0), abs=1e-9)
    assert out.ramp.positive_count == 3
    assert out.ramp.median_ramp == pytest.approx(4.0, abs=1e-9)
    # the first prior's replay is a +$48.70 net on a $200.65 debit
    assert out.prior_returns[0] == pytest.approx(48.70 / 200.65, rel=1e-9)


def test_score_components_by_hand_and_unavailable_ones_are_named() -> None:
    out = _run(_target())
    assert out.score is not None
    comps = out.score.components
    assert comps["ramp_count"] == pytest.approx(1.0)
    assert comps["median_ramp"] == pytest.approx(2 / 3, abs=1e-9)
    assert comps["spread"] == pytest.approx(2 / 3, abs=1e-9)
    assert set(out.score.unavailable) == {"liquidity", "iv_rank", "trend", "macro"}
    assert out.score.score == pytest.approx(1 / 3, abs=1e-9)


def test_a_missing_prior_event_means_insufficient_history_and_no_trade() -> None:
    out = _run(_target(), priors=_priors()[1:])
    assert not out.eligible
    assert out.reasons == ("insufficient_history",)
    assert out.trade is None and out.result is None


def test_wide_spread_at_the_cutoff_blocks_the_entry() -> None:
    out = _run(_target(cutoff=(2.30, 2.42, 0.34)))  # 0.12 wide against a 0.05 rule
    assert not out.eligible and out.reasons == ("spread_wide",)


def test_nothing_at_or_after_the_entry_session_changes_the_decision() -> None:
    base = _run(_target())
    moved = _run(_target(entry=(2.55, 2.60, 0.35), exit_=(3.30, 3.40, 0.41)))
    assert moved.eligible and moved.contract_id == base.contract_id
    assert moved.reasons == base.reasons == ()
    assert moved.ramp == base.ramp
    assert moved.score == base.score
    # only the fill moved: ask 2.60, bid 3.30: net 100 * 0.70 - 1.30 = 68.70, debit 260.65
    assert moved.result is not None
    assert moved.result.net == pytest.approx(68.70)
    assert moved.result.debit == pytest.approx(260.65)


def test_a_missing_exit_quote_is_unresolved_and_keeps_its_full_debit_loss() -> None:
    target = _target()
    exit_day = t_minus(CAL, _version(date(2026, 2, 4)), 1)
    stripped = replace(
        target, snapshots={d: s for d, s in target.snapshots.items() if d != exit_day}
    )
    out = _run(stripped)
    assert out.eligible and out.trade is not None and out.result is not None
    assert out.result.status == "unresolved"
    assert out.result.net is None
    assert out.result.downside_bound_net == pytest.approx(-240.65)
    assert not out.result.promotable


def test_stop_and_target_fire_on_the_first_close_that_reaches_them() -> None:
    version = _version(date(2026, 2, 4))
    entry_day = t_minus(CAL, version, 10)
    mid_day = t_minus(CAL, version, 5)
    target = _target()
    contract = target.snapshots[entry_day].chain[0].contract
    snaps = dict(target.snapshots)
    snaps[mid_day] = _snapshot(mid_day, contract, 4.85, 4.95, 0.42)  # bid above 2.40 * 2 = 4.80
    hit = replace(target, snapshots=snaps)
    out = _run(hit, rule=Rule(10, 1, target_pct=1.0))
    assert out.exit_rule == "target" and out.exit_day == mid_day and out.exit_bid == 4.85
    stop = dict(target.snapshots)
    stop[mid_day] = _snapshot(mid_day, contract, 1.15, 1.25, 0.30)  # bid under 2.40 * 0.5 = 1.20
    out = _run(replace(target, snapshots=stop), rule=Rule(10, 1, stop_pct=0.5))
    assert out.exit_rule == "stop" and out.exit_bid == 1.15


def test_evaluate_event_and_evaluate_cell_agree_and_a_shared_cache_changes_nothing() -> None:
    everyone = [*_priors(), _target()]
    plain = evaluate_cell(everyone, Rule(), CAL, universe=UNIVERSE, history_start=HISTORY)
    cache: dict = {}
    cached = evaluate_cell(
        everyone, Rule(), CAL, universe=UNIVERSE, history_start=HISTORY, cache=cache
    )
    assert plain == cached and cache
    target = _target()
    direct = evaluate_event(
        target, everyone, Rule(), CAL, universe=UNIVERSE, history_start=HISTORY, norms=None
    )
    assert direct.return_on_debit == pytest.approx(68.70 / 240.65, rel=1e-9)


# --- scan rows -------------------------------------------------------------------


def test_scan_row_is_indicative_and_uses_the_cutoff_quote() -> None:
    version = _version(date(2026, 2, 4))
    as_of = t_minus(CAL, version, 11)
    rows = scan_events(
        [*_priors(), _target()], CAL, as_of=as_of, exit_k=1, expiry="after_14d",
        spread=Rule().spread, universe=UNIVERSE, history_start=HISTORY,
    )  # fmt: skip
    assert [r.event_id for r in rows] == ["TST-2026Q1"]
    row = rows[0]
    assert row.indicative and row.trade is None and row.result is None
    assert row.entry_day == t_minus(CAL, version, 10) == next_session(CAL, as_of)
    assert row.entry_ask == 2.42 and row.call_mid == pytest.approx(2.40)
    assert row.spread_abs == pytest.approx(0.04)
    assert row.score is not None and row.eligible


def test_scan_skips_events_already_released_or_outside_the_entry_window() -> None:
    version = _version(date(2026, 2, 4))
    early = t_minus(CAL, version, 40)  # next session is T-39: outside T-15..T-5
    assert not scan_events(
        [*_priors(), _target()], CAL, as_of=early, exit_k=1, expiry="after_14d",
        spread=Rule().spread, universe=UNIVERSE, history_start=HISTORY,
    )  # fmt: skip
    after = release_date(version) + timedelta(days=1)
    assert not scan_events(
        [*_priors(), _target()], CAL, as_of=after, exit_k=1, expiry="after_14d",
        spread=Rule().spread, universe=UNIVERSE, history_start=HISTORY,
    )  # fmt: skip


# --- training window -------------------------------------------------------------


def _split(name: str, season: str, entry: date, exit_: date) -> SplitEvent:
    return SplitEvent(name, season, entry, exit_)


def test_ob12_current_regime_uses_nothing_before_the_regime_start() -> None:
    """Scenario: OB12 Regime window versus pre-regime training. current-regime half."""
    events = [
        _split("old", "2024Q4", date(2024, 11, 1), date(2024, 11, 20)),
        _split("a", "2025Q1", date(2025, 2, 1), date(2025, 2, 20)),
        _split("b", "2025Q2", date(2025, 5, 1), date(2025, 5, 20)),
        _split("c", "2025Q3", date(2025, 8, 1), date(2025, 8, 20)),
    ]
    blocks = assign_blocks(events, training="current-regime", regime_start=date(2025, 1, 20))
    assert "old" in blocks.excluded
    used = {*blocks.selection, *blocks.heldout, *blocks.purged}
    assert "old" not in used
    assert blocks.heldout == ("c",)  # the last season is the untouched block


def test_ob12_pre_regime_fits_before_the_start_and_holds_the_regime_window_out() -> None:
    """Scenario: OB12 Regime window versus pre-regime training. pre-regime half."""
    events = [
        _split("old1", "2024Q2", date(2024, 5, 1), date(2024, 5, 20)),
        _split("old2", "2024Q3", date(2024, 8, 1), date(2024, 8, 20)),
        _split("new1", "2025Q1", date(2025, 2, 1), date(2025, 2, 20)),
        _split("new2", "2025Q2", date(2025, 5, 1), date(2025, 5, 20)),
    ]
    blocks = assign_blocks(events, training="pre-regime", regime_start=date(2025, 1, 20))
    assert blocks.selection == ("old1", "old2")
    assert blocks.heldout == ("new1", "new2")


def test_ob13_the_default_partition_argument_is_current_regime() -> None:
    """Scenario: OB13 Pre-regime training is opt-in. The pipeline default is current-regime."""
    from sobres.core.options.evaluation import DEFAULT_REGIME_START, regime_partition

    part = regime_partition(
        [_split("x", "2025Q1", date(2025, 2, 1), date(2025, 2, 10))],
        regime_start=DEFAULT_REGIME_START,
    )
    assert part.mode == "current-regime"
    assert date(2025, 1, 20) == DEFAULT_REGIME_START


def test_a_grid_with_too_few_seasons_says_no_held_out_block_exists() -> None:
    events = [_split("only", "2025Q1", date(2025, 2, 1), date(2025, 2, 20))]
    blocks = assign_blocks(events, training="current-regime", regime_start=date(2025, 1, 20))
    assert blocks.heldout == ()
    assert blocks.note is not None and "in-sample" in blocks.note


def test_default_horizon_covers_the_entry_window_with_slack() -> None:
    """0023 EC9: no T-15 release is ever further out than the default scan horizon.

    The furthest release that still has entry offset T-15 is the 16th session counted from
    the entry day (offset is the number of sessions in ``[entry, release)``). Checked for
    every day of 2025 and 2026 against the NYSE calendar; the worst case is 27 days, around
    Christmas and Juneteenth, so 28 leaves a day of slack.
    """
    from sobres.core.options.pipeline import DEFAULT_SCAN_HORIZON_DAYS, ENTRY_MAX

    calendar = nyse_calendar(range(2024, 2028))
    worst = 0
    day = date(2025, 1, 1)
    while day <= date(2026, 12, 31):
        entry = day + timedelta(days=1)
        while not calendar.is_session(entry):
            entry += timedelta(days=1)
        release, sessions = entry, 1
        while sessions <= ENTRY_MAX:
            release += timedelta(days=1)
            sessions += calendar.is_session(release)
        worst = max(worst, (release - day).days)
        day += timedelta(days=1)
    assert worst == 27
    assert worst < DEFAULT_SCAN_HORIZON_DAYS
