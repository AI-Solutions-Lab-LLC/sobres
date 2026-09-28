"""Contract and event eligibility (0018 OD2, OD4).

Rejections return the specific reason; nothing is silently assumed usable.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable
from datetime import datetime
from zoneinfo import ZoneInfo

from sobres.core.options.models import EarningsEventVersion, OptionContract, OptionQuote

NEW_YORK = ZoneInfo("America/New_York")
STANDARD_MULTIPLIER = 100
STANDARD_DELIVERABLE = "100 shares"
MIN_DISPLAYED_SIZE = 1


def contract_rejection(
    contract: OptionContract, quote: OptionQuote, *, min_size: int = MIN_DISPLAYED_SIZE
) -> str | None:
    """First reason the baseline cannot use this contract and quote, or None."""
    if contract.multiplier is None:
        return "unknown_multiplier"
    if contract.multiplier != STANDARD_MULTIPLIER:
        return "nonstandard_multiplier"
    if contract.deliverable != STANDARD_DELIVERABLE or contract.corporate_action_version:
        return "adjusted_deliverable"
    if contract.exercise_style != "american" or contract.settlement != "physical":
        return "unsupported_settlement"
    if contract.currency != "USD":
        return "non_usd_quote"
    if quote.quoted_at.astimezone(NEW_YORK).date() != quote.session:
        return "stale_quote"
    if quote.bid <= 0:
        return "zero_bid"
    if quote.ask < quote.bid:
        return "crossed_quote"
    if quote.ask_size < min_size or quote.bid_size < min_size:
        return "insufficient_size"
    return None


def event_as_of(
    versions: Iterable[EarningsEventVersion], cutoff: datetime
) -> EarningsEventVersion | None:
    """The version of an event known at ``cutoff``: highest version available by then."""
    known = [v for v in versions if v.available_at <= cutoff]
    return max(known, key=lambda v: v.version) if known else None


def event_eligibility(
    versions: Iterable[EarningsEventVersion], cutoff: datetime
) -> tuple[EarningsEventVersion | None, str | None]:
    """The usable version at ``cutoff`` or the reason the event is excluded."""
    version = event_as_of(versions, cutoff)
    if version is None:
        return None, "unavailable_at_cutoff"
    if version.status != "confirmed":
        return None, "unconfirmed_at_cutoff"
    return version, None


def coverage(reasons: Iterable[str | None]) -> dict[str, int]:
    """Counts of each exclusion reason, with ``eligible`` for the None entries."""
    counts = Counter("eligible" if r is None else r for r in reasons)
    return dict(counts)
