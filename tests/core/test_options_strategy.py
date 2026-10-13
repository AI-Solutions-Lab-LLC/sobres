"""Strategy selection, gates and exits against hand-computed answers (0018 B2).

Scenarios: EO1 Baseline entry and exit
Scenarios: EO4 No qualifying setup or stop hit
Scenarios: EO12 Contract selection by delta and expiry rule
Scenarios: EO13 Universe by market cap, sector and study window
Scenarios: EO14 Absolute spread gate with sensitivity
Scenarios: OD4 Adjusted or illiquid contract
Scenarios: OD5 Held call survives an ATM change
Scenarios: OB10 Close-evaluated stops and targets
"""

from __future__ import annotations

import random
from dataclasses import replace
from datetime import UTC, date, datetime

import pytest

from sobres.core.options.calendar import NEW_YORK, nyse_calendar
from sobres.core.options.features import RampHistory
from sobres.core.options.models import (
    EarningsEventVersion,
    OptionContract,
    OptionQuote,
    UniverseMember,
)
from sobres.core.options.strategy import (
    ChainQuote,
    Close,
    EntryDecision,
    EntryRequest,
    ExitRules,
    SessionSnapshot,
    SpreadRule,
    abstention_counts,
    atm_strike,
    decide_entry,
    entry_fill,
    evaluate_exit,
    held_quote,
    select_contract,
    signal_cutoff,
    spread_threshold_counts,
)
from sobres.core.options.universe import UniverseConfig

CAL = nyse_calendar([2025, 2026, 2027])
RELEASE = date(2026, 3, 12)  # a Thursday
NEAR = date(2026, 3, 13)  # next Friday
FAR = date(2026, 3, 27)  # Friday, 15 days after the release
OK_RAMP = RampHistory("ok", (3.1, -0.4, 2.2), 2, 2.2, 3)


def _quote(
    cid: str, session: date, bid: float, ask: float, delta: float | None = None, iv: float = 0.4
) -> OptionQuote:
    at = datetime(session.year, session.month, session.day, 15, 59, tzinfo=NEW_YORK)
    return OptionQuote(
        cid,
        session,
        bid,
        ask,
        10,
        10,
        101.30,
        at,
        at.astimezone(UTC),
        delta=delta,
        iv=iv,
    )


def _call(vendor: str, expiry: date, strike: float, **kw: object) -> OptionContract:
    return OptionContract(vendor, "AAA", expiry, "C", strike, **kw)  # type: ignore[arg-type]


def _cq(
    expiry: date,
    strike: float,
    delta: float | None,
    session: date,
    bid: float = 2.35,
    ask: float = 2.40,
) -> ChainQuote:
    vid = f"AAA-{expiry:%y%m%d}-{strike:g}"
    return ChainQuote(_call(vid, expiry, strike), _quote(vid, session, bid, ask, delta))


def _event() -> EarningsEventVersion:
    at = datetime(2026, 3, 12, 16, 30, tzinfo=NEW_YORK)
    return EarningsEventVersion(
        "AAA", "2026Q1", 1, at, "AMC", "confirmed", "https://example.test", at, at, at
    )


def _chain(session: date, *, deltas: bool = True) -> tuple[ChainQuote, ...]:
    d = (lambda v: v) if deltas else (lambda v: None)
    return (
        _cq(NEAR, 100, d(0.55), session),
        _cq(NEAR, 105, d(0.20), session),
        _cq(FAR, 100, d(0.56), session),
        _cq(FAR, 105, d(0.47), session),
    )


def test_eo12_contract_selection_by_delta_and_expiry_rule() -> None:
    """EO12 Contract selection by delta and expiry rule."""
    chain = _chain(date(2026, 3, 2))
    later = select_contract(chain, 101.30, RELEASE, "after_14d")
    assert later.contract is not None
    assert (later.contract.expiry, later.contract.strike) == (FAR, 105)  # |0.47-.5| < |0.56-.5|
    assert later.flags == ()
    first = select_contract(chain, 101.30, RELEASE, "first_after")
    assert first.contract is not None
    assert (first.contract.expiry, first.contract.strike) == (NEAR, 100)  # 0.55 beats 0.20
    # no delta: nearest the underlying, flagged
    bare = select_contract(_chain(date(2026, 3, 2), deltas=False), 101.30, RELEASE)
    assert bare.contract is not None and bare.contract.strike == 100
    assert bare.flags == ("delta_unavailable",)
    # equidistant strikes go to the lower one
    tie = select_contract(_chain(date(2026, 3, 2), deltas=False), 102.5, RELEASE)
    assert tie.contract is not None and tie.contract.strike == 100
    # equal delta distance goes to the lower strike
    eq = (_cq(FAR, 105, 0.45, RELEASE), _cq(FAR, 100, 0.55, RELEASE))
    pick = select_contract(eq, 101.0, RELEASE)
    assert pick.contract is not None and pick.contract.strike == 100
    # no expiry 14 days out: nothing selected, reason kept
    none = select_contract((_cq(NEAR, 100, 0.5, RELEASE),), 101.0, RELEASE, "after_14d")
    assert none.contract is None and none.reason == "no_eligible_expiry"


def _request(**kw: object) -> EntryRequest:
    base = EntryRequest(
        member=UniverseMember("AAA", "Information Technology", 50e9, us_listed=True),
        event=_event(),
        entry_session=CAL.session_before(RELEASE, 10),
        exit_session=CAL.session_before(RELEASE, 1),
        ramp=OK_RAMP,
    )
    return replace(base, **kw)  # type: ignore[arg-type]


def _snaps(entry: date, *, bid: float = 2.35, ask: float = 2.40) -> dict[date, SessionSnapshot]:
    cutoff = signal_cutoff(CAL, entry)
    out: dict[date, SessionSnapshot] = {}
    for s in (CAL.session_before(cutoff, 1), cutoff, entry, CAL.session_before(RELEASE, 1)):
        chain = tuple(
            ChainQuote(c.contract, replace(c.quote, session=s, bid=bid, ask=ask, quoted_at=_at(s)))
            for c in _chain(s)
        )
        out[s] = SessionSnapshot(s, 101.30, chain)
    return out


def _at(s: date) -> datetime:
    return datetime(s.year, s.month, s.day, 15, 59, tzinfo=NEW_YORK)


def test_eo1_baseline_entry_and_exit() -> None:
    """EO1 Baseline entry and exit."""
    req = _request()
    assert signal_cutoff(CAL, req.entry_session) == CAL.session_before(req.entry_session, 1)
    snaps = _snaps(req.entry_session)
    decision = decide_entry(req, snaps, CAL)
    assert decision.enter and decision.reasons == ()
    assert decision.contract is not None and decision.contract.strike == 105
    assert decision.cutoff == signal_cutoff(CAL, req.entry_session)
    # the fill is the valid regular-session ask at the entry close
    entry_quote = next(
        c.quote
        for c in snaps[req.entry_session].chain
        if c.contract.strike == 105 and c.contract.expiry == FAR
    )
    assert entry_fill(entry_quote, decision.contract) == (2.40, None)
    # a crossed or zero bid at the entry close is a refusal, never a later entry
    bad = replace(entry_quote, bid=0.0)
    assert entry_fill(bad, decision.contract) == (None, "zero_bid")
    # scheduled exit at the T-1 close when no rule fires
    ex = evaluate_exit(
        entry_session=req.entry_session,
        exit_session=req.exit_session,
        entry_ask=2.40,
        entry_iv=0.40,
        t3_session=CAL.session_before(RELEASE, 3),
        closes=[Close(req.exit_session, 2.90, 0.45)],
        rules=ExitRules(),
    )
    assert (ex.rule, ex.session, ex.price) == ("scheduled", req.exit_session, 2.90)


def test_no_lookahead() -> None:
    """Perturbing every observation at or after the entry session leaves decisions unchanged."""
    req = _request()
    base = _snaps(req.entry_session)
    want = decide_entry(req, base, CAL)
    rng = random.Random(7)
    for _ in range(25):
        perturbed = {}
        for s, snap in base.items():
            if s < req.entry_session:
                perturbed[s] = snap
                continue
            chain = tuple(
                ChainQuote(
                    replace(c.contract, strike=c.contract.strike + rng.uniform(-3, 3)),
                    replace(
                        c.quote,
                        bid=rng.uniform(0, 50),
                        ask=rng.uniform(0, 50),
                        delta=rng.uniform(0, 1),
                        iv=rng.uniform(0.05, 3),
                    ),
                )
                for c in snap.chain
            )
            perturbed[s] = SessionSnapshot(s, rng.uniform(1, 500), chain)
        # a session that only exists after the entry day cannot appear either
        perturbed[date(2026, 3, 30)] = SessionSnapshot(date(2026, 3, 30), 1.0, ())
        assert decide_entry(req, perturbed, CAL) == want
    # control: the same test has power, moving the cutoff session does change the decision
    moved = dict(base)
    cutoff = want.cutoff
    assert cutoff is not None
    wide = tuple(
        ChainQuote(c.contract, replace(c.quote, bid=1.0, ask=3.0)) for c in base[cutoff].chain
    )
    moved[cutoff] = SessionSnapshot(cutoff, 101.30, wide)
    assert decide_entry(req, moved, CAL) != want


def test_eo13_universe_by_market_cap_sector_and_study_window() -> None:
    """EO13 Universe by market cap, sector and study window."""
    snaps = _snaps(_request().entry_session)
    cases = {
        "cap_below_band": UniverseMember("AAA", "Information Technology", 4e9, us_listed=True),
        "cap_above_band": UniverseMember("AAA", "Information Technology", 250e9, us_listed=True),
        "sector_excluded": UniverseMember("AAA", "Energy", 50e9, us_listed=True),
    }
    tech_only = UniverseConfig(sectors=("Information Technology",))
    for reason, member in cases.items():
        d = decide_entry(_request(member=member, universe=tech_only), snaps, CAL)
        assert not d.enter and d.primary_reason == reason
    # a sector named in the config is allowed through
    cfg = UniverseConfig(sectors=("Information Technology", "Health Care"))
    ok = decide_entry(
        _request(member=UniverseMember("AAA", "Health Care", 50e9, us_listed=True), universe=cfg),
        snaps,
        CAL,
    )
    assert ok.enter
    # an event before the study window is excluded with its own reason
    early = replace(
        _event(),
        release_at=datetime(2025, 1, 10, 16, 30, tzinfo=NEW_YORK),
    )
    d = decide_entry(_request(event=early), snaps, CAL)
    assert "outside_study_window" in d.reasons


def test_eo14_absolute_spread_gate_with_sensitivity() -> None:
    """EO14 Absolute spread gate with sensitivity."""
    entry = _request().entry_session
    tight = decide_entry(_request(), _snaps(entry, bid=2.35, ask=2.40), CAL)
    wide = decide_entry(_request(), _snaps(entry, bid=2.30, ask=2.45), CAL)
    assert tight.enter
    assert not wide.enter and wide.reasons == ("spread_wide",)
    assert tight.spread_rel == pytest.approx(0.05 / 2.375)  # 2.1%
    assert wide.spread_rel == pytest.approx(0.15 / 2.375)  # 6.3%
    assert round(100 * (tight.spread_rel or 0), 1) == 2.1
    assert round(100 * (wide.spread_rel or 0), 1) == 6.3
    # eligible counts at each pre-registered threshold ($0.05, $0.10, $0.20, 10% of mid)
    counts = spread_threshold_counts([(2.35, 2.40), (2.30, 2.45), (2.10, 2.45), (1.00, 1.09)])
    assert counts == {"abs_0.05": 1, "abs_0.1": 2, "abs_0.2": 3, "rel_mid_0.1": 3}
    # loosening the rule turns the wide quote into an entry
    assert (
        decide_entry(
            _request(spread=SpreadRule("abs", 0.10)), _snaps(entry, bid=2.30, ask=2.45), CAL
        ).enter
        is False
    )
    assert decide_entry(
        _request(spread=SpreadRule("abs", 0.20)), _snaps(entry, bid=2.30, ask=2.45), CAL
    ).enter


def test_eo4_no_qualifying_setup_abstains_with_reason_counts() -> None:
    """EO4 No qualifying setup or stop hit."""
    entry = _request().entry_session
    snaps = _snaps(entry)
    t1 = CAL.session_before(RELEASE, 1)
    decisions: list[EntryDecision] = [
        decide_entry(_request(), snaps, CAL),
        decide_entry(
            _request(ramp=RampHistory("insufficient_history", qualifying_events=2)), snaps, CAL
        ),
        decide_entry(
            _request(macro_dates=frozenset({t1})), snaps, CAL
        ),  # T-1 is both the exit and T-1
        decide_entry(
            _request(
                exit_session=CAL.session_before(RELEASE, 2),
                macro_dates=frozenset({CAL.session_before(RELEASE, 2)}),
            ),
            snaps,
            CAL,
        ),
        decide_entry(_request(), {}, CAL),
        decide_entry(_request(), _snaps(entry, bid=2.30, ask=2.45), CAL),
    ]
    assert [d.enter for d in decisions] == [True, False, False, False, False, False]
    assert abstention_counts(decisions) == {
        "entered": 1,
        "insufficient_history": 1,
        "macro_veto": 2,
        "no_cutoff_data": 1,
        "spread_wide": 1,
    }
    # a planned exit on a macro day vetoes even when T-1 is clear
    exit_day = CAL.session_before(RELEASE, 2)
    d = decide_entry(_request(exit_session=exit_day, macro_dates=frozenset({exit_day})), snaps, CAL)
    assert d.primary_reason == "macro_veto"
    # abstaining never selects a contract or a substitute structure
    assert not any(d.enter for d in decisions[1:])


def test_od4_adjusted_or_illiquid_contract() -> None:
    """OD4 Adjusted or illiquid contract."""
    entry = _request().entry_session
    cutoff = signal_cutoff(CAL, entry)
    base = _snaps(entry)
    target = next(
        c for c in base[cutoff].chain if c.contract.strike == 105 and c.contract.expiry == FAR
    )
    variants = {
        "adjusted_deliverable": replace(target.contract, deliverable="100 shares + cash"),
        "unknown_multiplier": replace(target.contract, multiplier=None),
        "non_usd_quote": replace(target.contract, currency="CAD"),
    }
    for reason, contract in variants.items():
        chain = tuple(
            ChainQuote(contract, c.quote) if c is target else c for c in base[cutoff].chain
        )
        snaps = {**base, cutoff: SessionSnapshot(cutoff, 101.30, chain)}
        d = decide_entry(_request(), snaps, CAL)
        assert not d.enter and reason in d.reasons
    for reason, quote in {
        "zero_bid": replace(target.quote, bid=0.0),
        "crossed_quote": replace(target.quote, bid=2.50, ask=2.40),
        "insufficient_size": replace(target.quote, ask_size=0),
    }.items():
        chain = tuple(
            ChainQuote(c.contract, quote) if c is target else c for c in base[cutoff].chain
        )
        snaps = {**base, cutoff: SessionSnapshot(cutoff, 101.30, chain)}
        d = decide_entry(_request(), snaps, CAL)
        assert not d.enter and d.reasons[0] == reason


def test_od5_held_call_survives_an_atm_change() -> None:
    """OD5 Held call survives an ATM change."""
    d = date(2026, 3, 10)
    chain = (
        _cq(FAR, 100, 0.9, d, bid=6.0, ask=6.2),
        _cq(FAR, 105, 0.5, d, bid=2.0, ask=2.1),
    )
    held_id = chain[0].contract.vendor_id
    # entered at 100 with the underlying at 101.30; it then moves to 106
    assert atm_strike(chain, 101.30) == 100
    assert atm_strike(chain, 106.0) == 105
    q = held_quote(chain, held_id)
    assert q is not None and (q.bid, q.ask) == (6.0, 6.2)  # valued on the original contract id
    assert held_quote(chain, "AAA-missing") is None
    closes = [Close(date(2026, 3, 9), 5.0), Close(d, q.bid)]
    ex = evaluate_exit(
        entry_session=date(2026, 3, 6),
        exit_session=d,
        entry_ask=4.0,
        entry_iv=None,
        t3_session=d,
        closes=closes,
        rules=ExitRules(),
    )
    assert (ex.rule, ex.price) == ("scheduled", 6.0)


def test_stops() -> None:
    """OB10 Close-evaluated stops and targets."""
    e, x = date(2026, 3, 2), date(2026, 3, 11)
    t3 = date(2026, 3, 9)
    days = [date(2026, 3, 3), date(2026, 3, 4), date(2026, 3, 5), date(2026, 3, 6)]
    # bought at 2.00, -50% stop: level 1.00; closes 1.40, 1.10, then bid 0.60
    closes = [
        Close(days[0], 1.40),
        Close(days[1], 1.10),
        Close(days[2], 0.60),
        Close(days[3], 0.20),
    ]
    ex = evaluate_exit(
        entry_session=e, exit_session=x, entry_ask=2.00, entry_iv=0.5, t3_session=t3,
        closes=closes, rules=ExitRules(stop_pct=0.5),
    )  # fmt: skip
    assert (ex.rule, ex.session, ex.price) == ("stop", days[2], 0.60)
    assert ex.level == pytest.approx(1.00)
    assert ex.overshoot == pytest.approx(0.40)
    assert ex.evaluation == "close-evaluated"
    # touching the level exactly is a stop with zero overshoot
    touch = evaluate_exit(
        entry_session=e, exit_session=x, entry_ask=2.00, entry_iv=None, t3_session=t3,
        closes=[Close(days[0], 1.00)], rules=ExitRules(stop_pct=0.5),
    )  # fmt: skip
    assert touch.overshoot == pytest.approx(0.0)
    # target +100%: level 4.00, bid 4.50, overshoot 0.50
    tgt = evaluate_exit(
        entry_session=e, exit_session=x, entry_ask=2.00, entry_iv=None, t3_session=t3,
        closes=[Close(days[0], 3.0), Close(days[1], 4.5)], rules=ExitRules(target_pct=1.0),
    )  # fmt: skip
    assert (tgt.rule, tgt.session, tgt.level, tgt.overshoot) == ("target", days[1], 4.0, 0.5)
    # iv_no_expansion: first close on or after T-3 with IV at or below entry IV
    ivs = [
        Close(date(2026, 3, 6), 2.1, 0.40),  # before T-3: low IV ignored
        Close(date(2026, 3, 9), 2.2, 0.52),  # T-3 but IV above entry
        Close(date(2026, 3, 10), 2.3, 0.50),  # equal to entry IV: fires
        Close(date(2026, 3, 11), 2.4, 0.30),
    ]
    iv = evaluate_exit(
        entry_session=e, exit_session=x, entry_ask=2.00, entry_iv=0.50, t3_session=t3,
        closes=ivs, rules=ExitRules(iv_no_expansion=True),
    )  # fmt: skip
    assert (iv.rule, iv.session, iv.price) == ("iv_no_expansion", date(2026, 3, 10), 2.3)
    assert (iv.iv_entry, iv.iv_exit) == (0.50, 0.50)
    # no rule, nothing after exit is read, a missing exit close is unconfirmed not late
    late = evaluate_exit(
        entry_session=e, exit_session=x, entry_ask=2.00, entry_iv=None, t3_session=t3,
        closes=[Close(date(2026, 3, 12), 0.01)], rules=ExitRules(stop_pct=0.5),
    )  # fmt: skip
    assert (late.rule, late.price, late.session) == ("exit_unconfirmed", None, None)
    # the entry day's own close is not evaluated
    same = evaluate_exit(
        entry_session=e, exit_session=x, entry_ask=2.00, entry_iv=None, t3_session=t3,
        closes=[Close(e, 0.1), Close(days[0], 2.0)], rules=ExitRules(stop_pct=0.5, target_pct=1.0),
    )  # fmt: skip
    assert same.rule == "exit_unconfirmed"
