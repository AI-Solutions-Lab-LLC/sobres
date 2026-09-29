"""Sleeve, per-name cap and optional fractional Kelly sizing (0018 B3).

Pure arithmetic. Sizing is paper only: no value here authorizes real money and
no Kelly fraction can lift a position above the per-name cap (design 4.2, 4.2a).

Kelly (Kelly 1956; Thorp 2006 for the fractional form): with win probability
``p`` and payoff odds ``b`` the growth-optimal fraction is ``f* = p - (1 - p) / b``.
Here ``p`` is Laplace smoothed, ``p_hat = (w + 1) / (N + 2)``, so three winners in
three events do not produce ``p_hat = 1``.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

from sobres.core.errors import UsageError

DEFAULT_ACCOUNT_EQUITY = 100_000.0
DEFAULT_SLEEVE = 0.05
DEFAULT_PER_NAME_CAP = 0.05
MAX_SLEEVE = 0.25
MAX_PER_NAME_CAP = 0.10
KELLY_MIN_EVENTS = 3
KELLY_MAX_EVENTS = 4
KELLY_SMALL_SAMPLE = 3
DEFAULT_KELLY_FRACTION = 0.25
_EPS = 1e-12


def resolve_sleeve(
    *,
    sleeve: float | None = None,
    sleeve_usd: float | None = None,
    account_equity: float = DEFAULT_ACCOUNT_EQUITY,
    allow_large_sleeve: bool = False,
) -> float:
    """Resolve the paper sleeve in USD from ``--sleeve`` or ``--sleeve-usd`` (design 6.2).

    ``--sleeve`` is a fraction of ``account_equity`` (default 0.05 of $100,000);
    ``--sleeve-usd`` is dollars and is refused together with an explicit fraction.
    A sleeve above 0.25 of equity needs ``allow_large_sleeve``.
    """
    if account_equity <= 0:
        raise UsageError("--account-equity must be positive")
    if sleeve is not None and sleeve_usd is not None:
        raise UsageError("--sleeve and --sleeve-usd cannot be used together")
    if sleeve_usd is not None:
        if sleeve_usd <= 0:
            raise UsageError("--sleeve-usd must be positive")
        fraction = sleeve_usd / account_equity
        usd = float(sleeve_usd)
    else:
        fraction = DEFAULT_SLEEVE if sleeve is None else sleeve
        if fraction <= 0:
            raise UsageError("--sleeve must be a positive fraction of account equity")
        usd = fraction * account_equity
    if fraction > MAX_SLEEVE + _EPS and not allow_large_sleeve:
        raise UsageError(
            f"sleeve is {fraction:.1%} of account equity; above {MAX_SLEEVE:.0%} needs "
            "--allow-large-sleeve"
        )
    return usd


def validate_per_name_cap(cap: float = DEFAULT_PER_NAME_CAP) -> float:
    """Refuse a per-name cap outside ``0 < cap <= 0.10``; no override exists."""
    if cap <= 0:
        raise UsageError("--per-name-cap must be positive")
    if cap > MAX_PER_NAME_CAP + _EPS:
        raise UsageError(
            f"--per-name-cap {cap} is above the {MAX_PER_NAME_CAP:.0%} limit; "
            "one name never takes more than 10% of the sleeve"
        )
    return cap


def contract_cost(ask: float, multiplier: int = 100, commission: float = 0.65) -> float:
    """Cash committed for one contract at entry: ``ask * M + c``."""
    return ask * multiplier + commission


def whole_contracts(budget: float, cost_per_contract: float) -> int:
    """Whole contracts affordable inside ``budget``; never a fraction, never negative."""
    if cost_per_contract <= 0 or budget <= 0:
        return 0
    return max(0, math.floor(budget / cost_per_contract + _EPS))


@dataclass(frozen=True)
class KellyEstimate:
    """Kelly inputs and result, reported on every Kelly-sized row (EO20)."""

    available: bool
    reason: str | None
    n_events: int
    returns: tuple[float, ...]
    win_probability: float | None = None
    payoff_odds: float | None = None
    raw_fraction: float | None = None
    applied_fraction: float | None = None
    kelly_fraction: float = DEFAULT_KELLY_FRACTION
    small_sample: bool = False
    label: str | None = None


def kelly_estimate(
    prior_returns: Sequence[float],
    kelly_fraction: float = DEFAULT_KELLY_FRACTION,
) -> KellyEstimate:
    """Fractional Kelly from replayed prior-event net returns on debit (design 4.2a).

    Uses the last four returns. ``p_hat = (w + 1) / (N + 2)``,
    ``b_hat = mean(r | r > 0) / mean(|r| | r <= 0)``, ``f* = p_hat - (1 - p_hat) / b_hat``,
    applied fraction ``kelly_fraction * max(f*, 0)``.

    Unavailable, never a fallback to the cap: fewer than three events, no positive
    return, a zero mean loss, or ``f* <= 0``. Three events set ``small_sample``; the
    caller logs it at WARNING (core does no logging).
    """
    if not 0 < kelly_fraction <= 1:
        raise UsageError("--kelly-fraction must satisfy 0 < k <= 1")
    rs = tuple(float(r) for r in prior_returns)[-KELLY_MAX_EVENTS:]
    n = len(rs)

    def unavailable(reason: str) -> KellyEstimate:
        return KellyEstimate(
            False,
            reason,
            n,
            rs,
            kelly_fraction=kelly_fraction,
            small_sample=n == KELLY_SMALL_SAMPLE,
        )

    if n < KELLY_MIN_EVENTS:
        return unavailable("insufficient_events")
    wins = [r for r in rs if r > 0]
    losses = [abs(r) for r in rs if r <= 0]
    if not wins:
        return unavailable("no_positive_return")
    mean_loss = sum(losses) / len(losses) if losses else 0.0
    if mean_loss <= _EPS:
        return unavailable("zero_mean_loss")
    p_hat = (len(wins) + 1) / (n + 2)
    b_hat = (sum(wins) / len(wins)) / mean_loss
    f_star = p_hat - (1 - p_hat) / b_hat
    if f_star <= 0:
        return KellyEstimate(
            False,
            "non_positive_edge",
            n,
            rs,
            p_hat,
            b_hat,
            f_star,
            0.0,
            kelly_fraction,
            n == KELLY_SMALL_SAMPLE,
        )
    small = n == KELLY_SMALL_SAMPLE
    return KellyEstimate(
        True,
        None,
        n,
        rs,
        p_hat,
        b_hat,
        f_star,
        kelly_fraction * f_star,
        kelly_fraction,
        small,
        "small-sample sizing input, not an expected growth rate or evidence of an edge"
        if small
        else None,
    )


def kelly_budget(
    estimate: KellyEstimate,
    *,
    sleeve: float,
    per_name_cap: float,
    available_cash: float,
) -> float:
    """Dollar budget under Kelly: ``min(f * sleeve, cap * sleeve, cash)``; reduce-only."""
    if not estimate.available or estimate.applied_fraction is None:
        return 0.0
    return max(
        0.0,
        min(estimate.applied_fraction * sleeve, per_name_cap * sleeve, available_cash),
    )


def fixed_cap_budget(*, sleeve: float, per_name_cap: float, available_cash: float) -> float:
    """Dollar budget in ``fixed-cap`` mode: ``min(cap * sleeve, cash)``."""
    return max(0.0, min(per_name_cap * sleeve, available_cash))
