"""Session arithmetic against hand-known calendar dates.

Scenarios: EO2 Calendar boundaries
"""

from __future__ import annotations

from datetime import UTC, date, datetime, time

import pytest

from sobres.core.errors import UsageError
from sobres.core.options import calendar as cal
from sobres.core.options.models import EarningsEventVersion

NY = cal.NEW_YORK
CAL = cal.nyse_calendar([2025, 2026, 2027])


def _event(
    release: datetime, session: str = "AMC", uncertain: bool = False
) -> EarningsEventVersion:
    stamp = datetime(2026, 1, 1, tzinfo=UTC)
    return EarningsEventVersion(
        "XYZ",
        "2026Q1",
        1,
        release,
        session,
        "confirmed",
        "https://example.test/ir",  # type: ignore[arg-type]
        stamp,
        stamp,
        stamp,
        time_uncertain=uncertain,
    )


def test_known_2026_holidays() -> None:
    """Known dates published by NYSE for 2026."""
    expected = {
        date(2026, 1, 1),
        date(2026, 1, 19),
        date(2026, 2, 16),
        date(2026, 4, 3),
        date(2026, 5, 25),
        date(2026, 6, 19),
        date(2026, 7, 3),
        date(2026, 9, 7),
        date(2026, 11, 26),
        date(2026, 12, 25),
    }
    assert cal.nyse_holidays(2026) == expected


def test_saturday_new_year_is_not_observed_on_friday() -> None:
    assert date(2027, 12, 31) not in cal.nyse_holidays(2027)
    assert date(2028, 1, 1).weekday() == 5


def test_early_closes_2026() -> None:
    assert CAL.early_closes >= {date(2026, 11, 27), date(2026, 12, 24)}
    assert date(2026, 7, 3) not in CAL.early_closes  # July 3 is the observed holiday
    assert CAL.close_time(date(2026, 11, 27)) == time(13, 0)
    assert CAL.close_time(date(2026, 11, 25)) == time(16, 0)


@pytest.mark.parametrize("session", ["BMO", "AMC"])
def test_eo2_calendar_boundaries_tuesday_release(session: str) -> None:
    """Scenario: EO2 Calendar boundaries. Tuesday BMO or AMC: T-1 Monday, T-2 Friday."""
    hour = 7 if session == "BMO" else 16
    event = _event(datetime(2026, 10, 27, hour, 30, tzinfo=NY), session)
    assert cal.t_minus(CAL, event, 1) == date(2026, 10, 26)
    assert cal.t_minus(CAL, event, 2) == date(2026, 10, 23)


def test_eo2_holiday_monday_skipped() -> None:
    """Scenario: EO2 Calendar boundaries. Monday holiday: T-1 is the prior Friday."""
    event = _event(datetime(2026, 9, 8, 7, 0, tzinfo=NY), "BMO")  # Tuesday after Labor Day
    assert cal.t_minus(CAL, event, 1) == date(2026, 9, 4)
    assert cal.t_minus(CAL, event, 2) == date(2026, 9, 3)


def test_release_date_uses_new_york_not_utc() -> None:
    """An 8 pm New York release is already the next UTC day; the NY date governs."""
    event = _event(datetime(2026, 10, 27, 20, 0, tzinfo=NY))
    assert event.release_at.astimezone(UTC).date() == date(2026, 10, 28)
    assert cal.release_date(event) == date(2026, 10, 27)


def test_eo2_early_close_fill_precedes_release() -> None:
    """Scenario: EO2 Calendar boundaries. Closing fills honor the early close."""
    event = _event(datetime(2026, 11, 30, 7, 0, tzinfo=NY), "BMO")
    exit_day = cal.t_minus(CAL, event, 1)
    assert exit_day == date(2026, 11, 27)
    assert CAL.close_at(exit_day) == datetime(2026, 11, 27, 13, 0, tzinfo=NY)
    assert cal.exit_precedes_release(CAL, exit_day, event)


def test_uncertain_bmo_bounds_exit_before_midnight_of_release_day() -> None:
    event = _event(datetime(2026, 10, 27, 7, 0, tzinfo=NY), "BMO", uncertain=True)
    assert cal.earliest_plausible_release(event) == datetime(2026, 10, 27, 0, 0, tzinfo=NY)
    assert cal.exit_precedes_release(CAL, date(2026, 10, 26), event)
    assert not cal.exit_precedes_release(CAL, date(2026, 10, 27), event)


def test_bad_offsets_and_non_sessions_are_usage_errors() -> None:
    with pytest.raises(UsageError):
        CAL.session_before(date(2026, 10, 27), 0)
    with pytest.raises(UsageError):
        CAL.close_time(date(2026, 10, 24))  # Saturday


def test_mx5_bo_and_ac_dates() -> None:
    """Scenario: MX5 BO and AC dates (0031). Dates read off the NYSE calendar for October
    2026, when Columbus Day trades: Wednesday 10/21 less ten sessions is Wednesday 10/07."""
    bo = _event(datetime(2026, 10, 21, 7, 0, tzinfo=NY), "BMO")
    ac = _event(datetime(2026, 10, 21, 16, 30, tzinfo=NY), "AMC")
    assert cal.report_date(CAL, bo) == date(2026, 10, 7)
    assert cal.entry_session(CAL, bo) == date(2026, 10, 8)  # T-9
    assert cal.report_date(CAL, ac) == date(2026, 10, 8)
    assert cal.entry_session(CAL, ac) == date(2026, 10, 9)  # T-8
    # time exits at 15:00 ET on S-1: the day before a BO release, the release day for AC
    assert CAL.session_before(cal.reaction_session(CAL, bo), 1) == date(2026, 10, 20)
    assert CAL.session_before(cal.reaction_session(CAL, ac), 1) == date(2026, 10, 21)
