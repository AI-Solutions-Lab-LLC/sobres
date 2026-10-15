"""Exchange-session arithmetic for earnings windows (0018, design section 1).

T-1 is the last exchange session strictly before the release's New York
calendar date; T-k counts back from there. A Tuesday BMO and a Tuesday AMC
release both give T-1 = Monday, which deliberately avoids trading the release
day. Holidays and early closes come from the rules below (NYSE regular
schedule, as published by NYSE); a special closure is passed in explicitly.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sobres.core.errors import UsageError
from sobres.core.options.models import EarningsEventVersion

NEW_YORK = ZoneInfo("America/New_York")
REGULAR_CLOSE = time(16, 0)
EARLY_CLOSE = time(13, 0)
CALENDAR_VERSION = "nyse-rules-1"
_MAX_SCAN_DAYS = 400


def _easter(year: int) -> date:
    """Gregorian Easter (Meeus/Jones/Butcher algorithm)."""
    a, b, c = year % 19, year // 100, year % 100
    d, e = divmod(b, 4)
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    ell = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * ell) // 451
    month, day = divmod(h + ell - 7 * m + 114, 31)
    return date(year, month, day + 1)


def _nth_weekday(year: int, month: int, weekday: int, n: int) -> date:
    first = date(year, month, 1)
    offset = (weekday - first.weekday()) % 7
    return first + timedelta(days=offset + 7 * (n - 1))


def _last_weekday(year: int, month: int, weekday: int) -> date:
    nxt = date(year + (month == 12), month % 12 + 1, 1)
    last = nxt - timedelta(days=1)
    return last - timedelta(days=(last.weekday() - weekday) % 7)


def _observed(d: date) -> date | None:
    """Saturday holidays close Friday, Sunday ones Monday."""
    if d.weekday() == 5:
        return d - timedelta(days=1)
    if d.weekday() == 6:
        return d + timedelta(days=1)
    return d


def nyse_holidays(year: int) -> set[date]:
    """Regular NYSE full-day closures falling in ``year``."""
    out: set[date] = set()
    new_year = date(year, 1, 1)
    if new_year.weekday() != 5:  # a Saturday New Year is not observed on Friday
        observed = _observed(new_year)
        if observed:
            out.add(observed)
    out.add(_nth_weekday(year, 1, 0, 3))  # Martin Luther King Jr. Day
    out.add(_nth_weekday(year, 2, 0, 3))  # Washington's Birthday
    out.add(_easter(year) - timedelta(days=2))  # Good Friday
    out.add(_last_weekday(year, 5, 0))  # Memorial Day
    if year >= 2022:
        juneteenth = _observed(date(year, 6, 19))
        if juneteenth:
            out.add(juneteenth)
    independence = _observed(date(year, 7, 4))
    if independence:
        out.add(independence)
    out.add(_nth_weekday(year, 9, 0, 1))  # Labor Day
    out.add(_nth_weekday(year, 11, 3, 4))  # Thanksgiving
    christmas = _observed(date(year, 12, 25))
    if christmas:
        out.add(christmas)
    return {d for d in out if d.year == year}


def nyse_early_closes(year: int, holidays: set[date]) -> set[date]:
    """1 pm closes: July 3, the day after Thanksgiving, December 24."""
    candidates = {
        date(year, 7, 3),
        _nth_weekday(year, 11, 3, 4) + timedelta(days=1),
        date(year, 12, 24),
    }
    return {d for d in candidates if d.weekday() < 5 and d not in holidays}


@dataclass(frozen=True)
class SessionCalendar:
    holidays: frozenset[date]
    early_closes: frozenset[date] = field(default_factory=frozenset)
    version: str = CALENDAR_VERSION

    def is_session(self, d: date) -> bool:
        return d.weekday() < 5 and d not in self.holidays

    def close_time(self, d: date) -> time:
        if not self.is_session(d):
            raise UsageError(f"{d.isoformat()} is not an exchange session")
        return EARLY_CLOSE if d in self.early_closes else REGULAR_CLOSE

    def close_at(self, d: date) -> datetime:
        return datetime.combine(d, self.close_time(d), tzinfo=NEW_YORK)

    def session_before(self, d: date, k: int = 1) -> date:
        """The k-th exchange session strictly before ``d`` (k=1 is the latest)."""
        if k < 1:
            raise UsageError("session offset k must be at least 1")
        cursor, found = d, 0
        for _ in range(_MAX_SCAN_DAYS):
            cursor -= timedelta(days=1)
            if self.is_session(cursor):
                found += 1
                if found == k:
                    return cursor
        raise UsageError(f"calendar has no {k} sessions before {d.isoformat()}")

    def session_after(self, d: date, k: int = 1) -> date:
        """The k-th exchange session strictly after ``d`` (k=1 is the next one)."""
        if k < 1:
            raise UsageError("session offset k must be at least 1")
        cursor, found = d, 0
        for _ in range(_MAX_SCAN_DAYS):
            cursor += timedelta(days=1)
            if self.is_session(cursor):
                found += 1
                if found == k:
                    return cursor
        raise UsageError(f"calendar has no {k} sessions after {d.isoformat()}")

    def sessions_between(self, start: date, end: date) -> int:
        """Sessions ``s`` with ``start < s <= end`` (zero when ``end <= start``)."""
        return sum(
            1
            for n in range(1, (end - start).days + 1)
            if self.is_session(start + timedelta(days=n))
        )


def nyse_calendar(years: Iterable[int], *, extra_closures: Iterable[date] = ()) -> SessionCalendar:
    """Calendar for ``years`` (include the year before and after any window)."""
    holidays: set[date] = set(extra_closures)
    early: set[date] = set()
    for year in years:
        year_holidays = nyse_holidays(year)
        holidays |= year_holidays
        early |= nyse_early_closes(year, year_holidays | set(extra_closures))
    return SessionCalendar(frozenset(holidays), frozenset(early))


def release_date(event: EarningsEventVersion) -> date:
    """The release's New York calendar date."""
    return event.release_at.astimezone(NEW_YORK).date()


def t_minus(calendar: SessionCalendar, event: EarningsEventVersion, k: int) -> date:
    """T-k for an event: k sessions before its New York release date."""
    return calendar.session_before(release_date(event), k)


REPORT_OFFSET = 10
"""Sessions from a scan-report's run date to the reaction session of its events.

0028 D7 set eleven; 0031 sets ten, so the scan runs after the close of ``S-10`` and the
entry check is the next session, ``S-9`` (T-9 for a release before the open, T-8 after it).
"""
ENTRY_OFFSET = 9
"""Sessions before the reaction session of the 12:00 ET entry check (0031 D6)."""


def reaction_session(calendar: SessionCalendar, event: EarningsEventVersion) -> date:
    """The first session in which the market can trade on the release (0028 design 1).

    The release date for a BMO release on a session; otherwise (AMC, or a release on a
    weekend or holiday) the first session after the release date.
    """
    day = release_date(event)
    if event.session == "BMO" and calendar.is_session(day):
        return day
    return calendar.session_after(day, 1)


def report_date(calendar: SessionCalendar, event: EarningsEventVersion) -> date:
    """The run date whose scan-report lists ``event``: 10 sessions before its reaction (0031).

    A BO release on D is therefore on the report 10 sessions before D, and an AC release
    on D on the report 9 sessions before D. 0028 used eleven (D7, D15).
    """
    return calendar.session_before(reaction_session(calendar, event), REPORT_OFFSET)


def entry_session(calendar: SessionCalendar, event: EarningsEventVersion) -> date:
    """The session of the 12:00 ET entry check: ``S-9`` (0031 MX5)."""
    return calendar.session_before(reaction_session(calendar, event), ENTRY_OFFSET)


def report_events(
    calendar: SessionCalendar, events: Iterable[EarningsEventVersion], run_date: date
) -> list[EarningsEventVersion]:
    """The events whose report date is ``run_date``, sorted by release date then ticker."""
    found = [e for e in events if report_date(calendar, e) == run_date]
    return sorted(found, key=lambda e: (release_date(e), e.security_id))


def last_closed_session(calendar: SessionCalendar, now: datetime) -> date:
    """The most recent session whose regular close has passed in New York (0028 SR23)."""
    local = now.astimezone(NEW_YORK)
    today = local.date()
    if calendar.is_session(today) and local >= calendar.close_at(today):
        return today
    return calendar.session_before(today, 1)


def earliest_plausible_release(event: EarningsEventVersion) -> datetime:
    """The earliest moment the release could be public, for exit deadlines.

    A precise timestamp stands. An uncertain BMO release could come at any time
    that morning, so its bound is midnight; an uncertain AMC one is bounded by
    the 4 pm close.
    """
    if not event.time_uncertain:
        return event.release_at.astimezone(NEW_YORK)
    day = release_date(event)
    if event.session == "BMO":
        return datetime.combine(day, time(0, 0), tzinfo=NEW_YORK)
    return datetime.combine(day, REGULAR_CLOSE, tzinfo=NEW_YORK)


def exit_precedes_release(
    calendar: SessionCalendar, exit_session: date, event: EarningsEventVersion
) -> bool:
    """True when the closing fill of ``exit_session`` is before any plausible release."""
    return calendar.close_at(exit_session) < earliest_plausible_release(event)
