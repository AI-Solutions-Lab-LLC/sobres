"""A release moved earlier after entry (0018 EO3), against hand-counted sessions.

Scenarios: EO3 Calendar revision after entry
"""

from __future__ import annotations

from datetime import UTC, date, datetime

from sobres.core.options import calendar as cal
from sobres.core.options.backtest import Trade, event_result
from sobres.core.options.models import EarningsEventVersion

NY = cal.NEW_YORK
CAL = cal.nyse_calendar([2026])


def _version(number: int, release: datetime) -> EarningsEventVersion:
    stamp = datetime(2026, 1, 1, tzinfo=UTC)
    return EarningsEventVersion(
        "XYZ", "2026Q3", number, release, "AMC", "confirmed",
        "https://example.test/ir",  # type: ignore[arg-type]
        stamp, stamp, stamp,
    )  # fmt: skip


def test_eo3_release_moved_earlier_breaches_the_planned_exit_and_names_an_earlier_one() -> None:
    """Scenario: EO3 Calendar revision after entry.

    Sessions: Thu 22 Oct, Fri 23, Mon 26, Tue 27, Wed 28, Thu 29 October 2026. The release is
    first Thu 29 Oct after the close, so T-1 is Wed 28. It is then moved to Tue 27 after the
    close: Wed 28 is no longer before the print, and the latest feasible exit is Mon 26.
    """
    original = _version(1, datetime(2026, 10, 29, 16, 30, tzinfo=NY))
    moved = _version(2, datetime(2026, 10, 27, 16, 30, tzinfo=NY))
    planned = cal.t_minus(CAL, original, 1)
    assert planned == date(2026, 10, 28)
    assert cal.exit_precedes_release(CAL, planned, original)
    assert not cal.exit_precedes_release(CAL, planned, moved)  # the plan now breaches
    earlier = cal.t_minus(CAL, moved, 1)
    assert earlier == date(2026, 10, 26) and cal.exit_precedes_release(CAL, earlier, moved)

    # An exit that can no longer happen before the print is a breach, never a safe fill.
    entry, bid, ask = date(2026, 10, 22), 2.35, 2.40
    missed = Trade("E", entry, bid, ask, planned, exit_bid=3.10, breach="release_before_exit")
    result = event_result(missed)
    assert result.status == "breached" and result.breach == "release_before_exit"
    assert result.net is None and result.return_on_debit is None
    assert not result.promotable
    assert result.downside_bound_net == -(1 * 100 * ask + 1 * 0.65)  # the whole debit (4.1)
