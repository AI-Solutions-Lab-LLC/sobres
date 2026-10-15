"""The daily pre-earnings report's pure rules (0028): membership, expiry, bracket, dividends,
the ramp window, Exclude Reason and the worked row.

Expected values are dates read off the NYSE 2026 calendar (Columbus Day trades,
Thanksgiving 2026-11-26 is closed) and prices from the Black-Scholes closed form, worked in
the docstring of ``test_sr8_worked_row_hand_computed`` and checked against an independent
SciPy implementation when the scenario was written. None is a number this code produced.
"""

from __future__ import annotations

import math
from datetime import UTC, date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from sobres.core.conventions import PERIODS_PER_YEAR
from sobres.core.options.calendar import (
    last_closed_session,
    nyse_calendar,
    reaction_session,
    report_date,
    report_events,
)
from sobres.core.options.features import RampHistory, ramp_history
from sobres.core.options.models import DividendSchedule, EarningsEventVersion
from sobres.core.options.pricing import bs_call, implied_vol
from sobres.core.options.scan_report import (
    GROUPS,
    Bracket,
    DividendCheck,
    GroupQuote,
    PriorRamp,
    RowInputs,
    assemble_row,
    bracket,
    dividend_check,
    flat_columns,
    order_reasons,
    projected_return,
    ramp_window,
    reason_vocabulary,
    sort_rows,
)
from sobres.core.options.strategy import select_expiry

NY = ZoneInfo("America/New_York")
CAL = nyse_calendar(range(2025, 2028))
DAILY = PERIODS_PER_YEAR["daily"]


def _event(ticker: str, day: date, session: str, status: str = "confirmed") -> EarningsEventVersion:
    hour = time(7, 0) if session == "BMO" else time(16, 30)
    when = datetime.combine(day, hour, tzinfo=NY)
    seen = datetime(2026, 9, 1, tzinfo=UTC)
    return EarningsEventVersion(
        ticker,
        "2026Q3",
        1,
        when,
        session,
        status,
        "https://example.test",
        seen,
        seen,
        seen,  # type: ignore[arg-type]
    )


# --- membership ---------------------------------------------------------------------


def test_sr1_bo_eleven_and_ac_ten_sessions_share_a_report() -> None:
    """Scenario: SR1 BO 11 sessions out and AC 10 sessions out share one report.

    Revised by 0031 (MXR1): ten sessions to the reaction session, so BO 10 and AC 9 out.
    """
    bo21 = _event("BO21", date(2026, 10, 21), "BMO")
    ac21 = _event("AC21", date(2026, 10, 21), "AMC")
    bo22 = _event("BO22", date(2026, 10, 22), "BMO")
    ac22 = _event("AC22", date(2026, 10, 22), "AMC")
    events = [bo21, ac21, bo22, ac22]
    assert [e.security_id for e in report_events(CAL, events, date(2026, 10, 8))] == [
        "AC21",
        "BO22",
    ]
    assert [e.security_id for e in report_events(CAL, events, date(2026, 10, 7))] == ["BO21"]
    assert [e.security_id for e in report_events(CAL, events, date(2026, 10, 9))] == ["AC22"]
    # each company is on exactly one report
    for e in events:
        days = [
            d
            for d in (date(2026, 10, 1) + timedelta(days=n) for n in range(30))
            if CAL.is_session(d) and e in report_events(CAL, events, d)
        ]
        assert len(days) == 1, e.security_id


def test_sr2_holidays_weekends_and_non_session_releases() -> None:
    """Scenario: SR2 Holidays and weekends. Dates revised by 0031: ten sessions, not eleven."""
    thanksgiving_week = _event("BOTG", date(2026, 11, 30), "BMO")
    assert reaction_session(CAL, thanksgiving_week) == date(2026, 11, 30)
    assert report_date(CAL, thanksgiving_week) == date(2026, 11, 13)
    ac_friday = _event("ACFR", date(2026, 10, 23), "AMC")
    assert reaction_session(CAL, ac_friday) == date(2026, 10, 26)
    assert report_date(CAL, ac_friday) == date(2026, 10, 12)
    bo_friday = _event("BOFR", date(2026, 10, 23), "BMO")
    assert report_date(CAL, bo_friday) == date(2026, 10, 9)
    # a BMO release on a Saturday reacts on the Monday, like an AMC release on the Friday
    saturday = _event("BOSA", date(2026, 10, 24), "BMO")
    assert reaction_session(CAL, saturday) == date(2026, 10, 26)
    assert report_date(CAL, saturday) == date(2026, 10, 12)
    # the 0031 design section 5 table
    assert report_date(CAL, _event("A", date(2026, 10, 21), "BMO")) == date(2026, 10, 7)
    assert report_date(CAL, _event("B", date(2026, 10, 21), "AMC")) == date(2026, 10, 8)
    assert report_date(CAL, _event("C", date(2026, 10, 22), "BMO")) == date(2026, 10, 8)


def test_sr23_default_and_explicit_run_dates() -> None:
    """Scenario: SR23 Default and explicit run dates."""
    before_close = datetime(2026, 10, 7, 10, 0, tzinfo=NY)
    assert last_closed_session(CAL, before_close) == date(2026, 10, 6)
    saturday = datetime(2026, 10, 10, 12, 0, tzinfo=NY)
    assert last_closed_session(CAL, saturday) == date(2026, 10, 9)
    after_close = datetime(2026, 10, 7, 16, 0, tzinfo=NY)
    assert last_closed_session(CAL, after_close) == date(2026, 10, 7)
    early_close = datetime(2026, 11, 27, 13, 5, tzinfo=NY)  # the day after Thanksgiving
    assert last_closed_session(CAL, early_close) == date(2026, 11, 27)
    assert not CAL.is_session(date(2026, 10, 10))  # the CLI turns this into exit 2


# --- expiry and strikes --------------------------------------------------------------


def test_sr5_ten_sessions_qualifies_six_does_not() -> None:
    """Scenario: SR5 Ten sessions qualifies, six does not."""
    listed = [date(2026, 10, 30), date(2026, 11, 6), date(2026, 11, 20)]
    assert CAL.sessions_between(date(2026, 10, 22), date(2026, 10, 30)) == 6
    assert CAL.sessions_between(date(2026, 10, 22), date(2026, 11, 6)) == 11
    assert CAL.sessions_between(date(2026, 10, 21), date(2026, 10, 30)) == 7
    assert CAL.sessions_between(date(2026, 10, 23), date(2026, 11, 6)) == 10
    for release in (date(2026, 10, 22), date(2026, 10, 21), date(2026, 10, 23)):
        assert select_expiry(listed, release, "after_10bd", CAL) == date(2026, 11, 6), release
    near = [date(2026, 10, 23), date(2026, 10, 30), date(2026, 11, 3)]  # within 9 sessions
    assert select_expiry(near, date(2026, 10, 21), "after_10bd", CAL) is None
    row = assemble_row(_inputs(expiry=None, bracket=None))
    assert row.reasons == ("No Expiry",)
    assert all(row.values()[c] is None for c in _option_columns())


def test_sr6_bracketing_strikes_with_and_without_an_exact_match() -> None:
    """Scenario: SR6 Bracketing strikes with and without an exact match."""
    strikes = [95.0, 100.0, 105.0, 110.0]
    assert bracket(strikes, 101.30) == Bracket(None, 100.0, 105.0)
    assert bracket(strikes, 100.00) == Bracket(100.0, 95.0, 105.0)
    assert bracket(strikes, 94.00) == Bracket(None, None, 95.0)
    row = assemble_row(_inputs(close=94.0, bracket=bracket(strikes, 94.0), quotes=_quotes(95.0)))
    assert row.reasons == ("No Strike: Largest ITM",)
    values = row.values()
    assert values["Largest ITM Call Description"] is None
    assert values["ATM Call Description"] is None
    # a blank ATM because no strike equals the close is not a reason
    plain = assemble_row(_inputs())
    assert plain.reasons == () and plain.values()["Exclude Reason"] is None


# --- dividends ------------------------------------------------------------------------


def test_sr15_declared_projected_and_after_expiry() -> None:
    """Scenario: SR15 Declared, projected and after expiry."""
    run, expiry = date(2026, 10, 7), date(2026, 11, 6)
    history = (date(2025, 11, 7), date(2026, 2, 6), date(2026, 5, 8), date(2026, 8, 7))
    declared_in = dividend_check(DividendSchedule((date(2026, 11, 2),), history), run, expiry)
    assert (declared_in.reason, declared_in.basis) == ("Dividend", "declared")
    declared_after = dividend_check(DividendSchedule((date(2026, 11, 9),), history), run, expiry)
    assert declared_after.reason is None
    projected = dividend_check(DividendSchedule((), history), run, expiry)
    assert (projected.reason, projected.basis) == ("Dividend", "projected")
    assert projected.projected == date(2026, 11, 6)  # last + median 91 days
    row = assemble_row(_inputs(dividend=projected))
    assert row.reasons == ("Dividend",)
    assert all(row.values()[c] is None for c in _option_columns())


def test_sr25_unavailable_dividend_data() -> None:
    """Scenario: SR25 Unavailable dividend data."""
    run, expiry = date(2026, 10, 7), date(2026, 11, 6)
    failed = dividend_check(None, run, expiry)
    assert failed.reason == "Dividend Data Unavailable"
    one = dividend_check(DividendSchedule((), (date(2026, 3, 2),)), run, expiry)
    assert one.reason == "Dividend Data Unavailable"
    none = dividend_check(DividendSchedule((), ()), run, expiry)
    assert none.reason is None
    stale = dividend_check(DividendSchedule((), (date(2024, 5, 1),)), run, expiry)
    assert stale.reason is None  # older than 24 months
    row = assemble_row(_inputs(dividend=failed))
    assert row.reasons == ("Dividend Data Unavailable",)
    assert all(row.values()[c] is None for c in _option_columns())


# --- ramp, history and the target IV -----------------------------------------------------


def test_sr12_ramp_offsets_follow_the_reaction_session() -> None:
    """Scenario: SR12 Ramp offsets follow the reaction session.

    0031 moves the report, and with it the ramp's first session, to ten sessions before the
    reaction (S-10); the target stays S-1.
    """
    bo = _event("X", date(2026, 7, 21), "BMO")
    ac = _event("X", date(2026, 4, 23), "AMC")
    ac_jan = _event("X", date(2026, 1, 27), "AMC")
    # BO: reaction is the release date; entry 10 sessions before it, target the day before
    assert reaction_session(CAL, bo) == date(2026, 7, 21)
    assert ramp_window(CAL, date(2026, 7, 21)) == (date(2026, 7, 7), date(2026, 7, 20))
    # AC: reaction is the next session; the target is the release date itself
    assert reaction_session(CAL, ac) == date(2026, 4, 24)
    assert ramp_window(CAL, date(2026, 4, 24)) == (date(2026, 4, 10), date(2026, 4, 23))
    assert reaction_session(CAL, ac_jan) == date(2026, 1, 28)
    assert ramp_window(CAL, date(2026, 1, 28)) == (date(2026, 1, 13), date(2026, 1, 27))
    priors = [
        _prior(date(2026, 1, 27), "AMC", date(2026, 1, 13), date(2026, 1, 27), 0.431, "inverted"),
        _prior(date(2026, 4, 23), "AMC", date(2026, 4, 10), date(2026, 4, 23), 0.396, "vendor"),
        _prior(date(2026, 7, 21), "BMO", date(2026, 7, 7), date(2026, 7, 20), 0.422, "inverted"),
    ]
    assert [p.ramp for p in priors] == pytest.approx([3.1, -0.4, 2.2])
    from sobres.core.options.features import PriorEventIv

    history = ramp_history(
        [PriorEventIv(p.release, p.iv_entry, p.iv_target) for p in priors],
        regime_start=date(2025, 1, 20),
        cutoff=date(2026, 10, 7),
    )
    assert history.status == "ok" and history.median_ramp == pytest.approx(2.2)


def test_sr13_insufficient_history_blanks_every_option_field() -> None:
    """Scenario: SR13 Insufficient history."""
    two = RampHistory("insufficient_history", qualifying_events=2)
    row = assemble_row(_inputs(ramp=two))
    values = row.values()
    assert values["Ticker"] == "TEST" and values["Market Cap"] == 250_000_000_000
    assert values["Last Closing Price"] == 101.30
    assert values["Earnings Date"] == "2026-10-22"
    assert values["Before Open/ After Close"] == "BO"
    assert len(_option_columns()) == 15
    assert all(values[c] is None for c in _option_columns())
    assert values["Exclude Reason"] == "Insufficient History"


def test_sr14_non_positive_target_iv_is_guarded() -> None:
    """Scenario: SR14 A non-positive target IV is guarded."""
    spot, strike = 101.30, 105.0
    years = 22 / DAILY
    rate = math.log(1.04)
    mid = bs_call(spot, strike, years, rate, 0.05).value
    assert mid is not None
    ramp = RampHistory("ok", (-6.0, -6.0, -6.0), 0, -6.0, 3)
    row = assemble_row(
        _inputs(ramp=ramp, quotes={"Smallest OTM": GroupQuote("otm", strike, mid, mid)})
    )
    g = {x.group: x for x in row.groups}["Smallest OTM"]
    assert g.description is not None and g.price == pytest.approx(mid)
    assert g.iv == pytest.approx(0.05, abs=1e-6)
    assert (g.target_iv, g.target_price) == (None, None)
    assert "Invalid Target IV: Smallest OTM" in row.reasons


def test_sr16_reason_vocabulary_and_order() -> None:
    """Scenario: SR16 Vocabulary and combination."""
    lower = 101.30 - 100.0 * math.exp(-math.log(1.04) * 22 / DAILY)
    quotes = {
        "Largest ITM": GroupQuote("itm", 100.0, lower - 0.15, lower - 0.10),  # impossible
        "Smallest OTM": GroupQuote("otm", 105.0, None, None),  # no quote
    }
    row = assemble_row(_inputs(quotes=quotes))
    assert row.values()["Exclude Reason"] == "No Quote: Smallest OTM; IV Unavailable: Largest ITM"
    vocabulary = set(reason_vocabulary())
    assert vocabulary == {
        "Insufficient History",
        "Dividend",
        "Dividend Data Unavailable",
        "No Expiry",
        "Provider Error",
        *(f"{r}: {g}" for r in ("No Strike", "No Quote", "IV Unavailable", "Invalid Target IV",
                                "Spread Wide")
          for g in ("ATM", "Largest ITM", "Smallest OTM")),
    }  # fmt: skip
    for reason in row.reasons:
        assert reason in vocabulary
    with pytest.raises(KeyError):
        order_reasons(["Missing Quote: ATM"])  # a spelling outside the vocabulary fails
    crossed = assemble_row(_inputs(quotes={"Largest ITM": GroupQuote("itm", 100.0, 6.3, 6.1)}))
    assert "No Quote: Largest ITM" in crossed.reasons
    zero_bid = assemble_row(_inputs(quotes={"Largest ITM": GroupQuote("itm", 100.0, 0.0, 6.1)}))
    assert "No Quote: Largest ITM" in zero_bid.reasons
    # a row reason stops evaluation: no group reason rides along
    stopped = assemble_row(_inputs(quotes=quotes, ramp=RampHistory("insufficient_history")))
    assert stopped.reasons == ("Insufficient History",)


def test_sr8_worked_row_hand_computed() -> None:
    """Scenario: SR8 Worked row, hand-computed from the closed form.

    Run 2026-10-07, BO 2026-10-22, close 101.30, expiry 2026-11-06. Sessions after 10/07
    through 11/06: 17 in October and 5 in November, T = 22/252. Target date 10/21 (the
    session before the reaction session 10/22): 12 sessions to expiry, T = 12/252.
    r = ln(1.04) = 0.039221. Prior ramps +3.1, -0.4, +2.2 have median 2.2 points.

    Largest ITM (K=100, mid 6.20): sigma solving c = 6.20 is 0.4511; target IV 0.4731;
    c(S=101.30, K=100, T=12/252, r, 0.4731) = 4.93.
    Smallest OTM (K=105, mid 3.85): sigma 0.4416; target 0.4636; c(..., K=105, ...) = 2.64.
    """
    assert CAL.sessions_between(date(2026, 10, 7), date(2026, 11, 6)) == 22
    assert CAL.session_after(date(2026, 10, 7), 10) == date(2026, 10, 21)
    assert CAL.sessions_between(date(2026, 10, 21), date(2026, 11, 6)) == 12
    assert round(math.log(1.04), 6) == 0.039221
    row = assemble_row(_inputs())
    g = {x.group: x for x in row.groups}
    itm, otm = g["Largest ITM"], g["Smallest OTM"]
    assert itm.price == pytest.approx(6.20) and otm.price == pytest.approx(3.85)
    assert round(itm.iv or 0, 4) == 0.4511 and round(itm.target_iv or 0, 4) == 0.4731
    assert round(itm.target_price or 0, 2) == 4.93
    assert round(otm.iv or 0, 4) == 0.4416 and round(otm.target_iv or 0, 4) == 0.4636
    assert round(otm.target_price or 0, 2) == 2.64
    assert g["ATM"].strike is None and row.reasons == ()
    assert itm.description == "TEST 2026-11-06 100 C"


def test_flat_columns_are_the_owner_columns_group_prefixed() -> None:
    columns = flat_columns()
    assert len(columns) == 21
    assert columns[:5] == [
        "Ticker",
        "Market Cap",
        "Last Closing Price",
        "Earnings Date",
        "Before Open/ After Close",
    ]
    assert columns[5] == "ATM Call Description" and columns[-2] == "Smallest OTM Target Call Price"
    assert columns[-1] == "Exclude Reason"


# --- helpers --------------------------------------------------------------------------


def _prior(
    release: date, session: str, entry: date, target: date, iv: float, src: Any
) -> PriorRamp:
    return PriorRamp(release, session, entry, target, "c", 0.40, iv, src)


def _option_columns() -> list[str]:
    return [c for c in flat_columns() if c.split(" ")[0] in {"ATM", "Largest", "Smallest"}]


def _quotes(*strikes: float) -> dict[str, GroupQuote]:
    return {
        "Smallest OTM": GroupQuote("otm", strikes[0], 3.83, 3.87),
    }


def _inputs(**changes: Any) -> RowInputs:
    base: dict[str, Any] = {
        "ticker": "TEST",
        "market_cap": 250e9,
        "close": 101.30,
        "release": date(2026, 10, 22),
        "session": "BMO",
        "run_date": date(2026, 10, 7),
        "target_date": date(2026, 10, 21),
        "years_now": 22 / DAILY,
        "years_target": 12 / DAILY,
        "rate": math.log(1.04),
        "ramp": RampHistory("ok", (3.1, -0.4, 2.2), 2, 2.2, 3),
        "dividend": DividendCheck(None),
        "expiry": date(2026, 11, 6),
        "bracket": Bracket(None, 100.0, 105.0),
        "quotes": {
            "Largest ITM": GroupQuote("O:TEST261106C00100000", 100.0, 6.18, 6.22),
            "Smallest OTM": GroupQuote("O:TEST261106C00105000", 105.0, 3.83, 3.87),
        },
    }
    base.update(changes)
    return RowInputs(**base)


def test_groups_are_in_the_owner_order() -> None:
    assert GROUPS == ("ATM", "Largest ITM", "Smallest OTM")
    assert implied_vol(6.20, 101.30, 100.0, 22 / DAILY, math.log(1.04)).value is not None


def test_sr29_rows_ranked_by_projected_return_unranked_last() -> None:
    """Scenario: SR29 Rows ranked by projected return, unranked rows last.

    Projected return is Target Call Price / Call Price - 1. A ramp large enough to beat 12
    sessions of decay ranks above the worked row; the worked row's best group is the ITM 100
    call, 4.93 / 6.20 - 1 = -20.5% (SR8's numbers), above the OTM call's 2.64 / 3.85 - 1.
    """
    worked = assemble_row(_inputs(ticker="NEG", release=date(2026, 10, 22)))
    big = RampHistory("ok", (25.0, 25.0, 25.0), 3, 25.0, 3)
    winner = assemble_row(_inputs(ticker="POS", release=date(2026, 10, 22), ramp=big))
    history = RampHistory("insufficient_history", qualifying_events=1)
    unranked = assemble_row(_inputs(ticker="AAA", release=date(2026, 10, 21), ramp=history))
    g = {x.group: x for x in worked.groups}
    itm, otm = projected_return(g["Largest ITM"]), projected_return(g["Smallest OTM"])
    assert itm is not None and otm is not None
    assert itm == pytest.approx(g["Largest ITM"].target_price / 6.20 - 1)  # type: ignore[operator]
    assert itm == pytest.approx(4.93 / 6.20 - 1, abs=1e-3)  # SR8 prints the target to 2 places
    assert itm > otm
    best_win = max(r for x in winner.groups if (r := projected_return(x)) is not None)
    assert best_win > 0
    ordered = sort_rows([unranked, worked, winner])
    assert [r.ticker for r in ordered] == ["POS", "NEG", "AAA"]
