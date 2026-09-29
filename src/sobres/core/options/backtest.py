"""Event ledger, Greeks attribution and paper portfolio layer (0018 B3).

Two ledgers with different jobs (design 4.1, 4.2):

* the equal-unit event ledger is primary and sleeve-independent: one contract, ask
  in, bid out, commissions both sides;
* the portfolio layer spends a paper sleeve on whole contracts in deterministic
  date-then-score order and marks open positions at bids.

Pure math over injected quotes. No I/O, no logging, no clock.

Known answer (design 4.1): two calls, ask 2.40, bid 3.10, multiplier 100, $0.65 per
contract-side. ``gross = q*M*(bid - ask) = 140.00``, ``fees = 2*q*c = 2.60``,
``net = 137.40``, ``debit = q*M*ask + q*c = 481.30``, return on debit 0.2855.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from typing import Literal

from sobres.core.errors import UsageError
from sobres.core.options.sizing import (
    DEFAULT_KELLY_FRACTION,
    KellyEstimate,
    contract_cost,
    fixed_cap_budget,
    kelly_budget,
    kelly_estimate,
    validate_per_name_cap,
    whole_contracts,
)

MULTIPLIER = 100
COMMISSION = 0.65
_EPS = 1e-9

FillVariant = Literal["ask_bid", "midpoint", "half_spread"]
SizingMode = Literal["fixed-cap", "kelly"]

# --- fills ----------------------------------------------------------------------


@dataclass(frozen=True)
class Trade:
    """One selected call with the observed quotes the ledgers need.

    ``exit_bid`` is ``None`` when no executable pre-event exit exists; ``breach``
    names a halt or early announcement. Either makes the event unresolved.
    ``marks`` are close bids by date for portfolio marking; ``prior_returns`` are the
    replayed prior-event net returns on debit used only by Kelly sizing.
    """

    event_id: str
    entry_date: date
    entry_bid: float
    entry_ask: float
    scheduled_exit: date
    exit_bid: float | None = None
    exit_ask: float | None = None
    exit_date: date | None = None
    score: float = 0.0
    ticker: str = ""
    season: str = ""
    breach: str | None = None
    marks: Mapping[date, float] = field(default_factory=dict)
    prior_returns: Sequence[float] = ()
    multiplier: int = MULTIPLIER

    @property
    def exit_on(self) -> date:
        return self.exit_date or self.scheduled_exit

    @property
    def resolved(self) -> bool:
        return self.exit_bid is not None and self.breach is None


def entry_price(trade: Trade, variant: FillVariant = "ask_bid") -> float:
    """Price paid to enter. ``ask_bid`` pays the ask; ``midpoint`` is the optimistic
    diagnostic; ``half_spread`` pays the ask plus half the quoted spread on top."""
    spread = trade.entry_ask - trade.entry_bid
    if variant == "ask_bid":
        return trade.entry_ask
    if variant == "midpoint":
        return trade.entry_ask - spread / 2
    if variant == "half_spread":
        return trade.entry_ask + spread / 2
    raise UsageError(f"unknown fill variant {variant!r}")


def exit_price(trade: Trade, variant: FillVariant = "ask_bid") -> float | None:
    """Price received on exit; ``None`` when there is no executable exit."""
    if trade.exit_bid is None:
        return None
    if trade.exit_ask is None:
        if variant == "ask_bid":
            return trade.exit_bid
        raise UsageError(f"variant {variant!r} needs the exit ask")
    spread = trade.exit_ask - trade.exit_bid
    if variant == "ask_bid":
        return trade.exit_bid
    if variant == "midpoint":
        return trade.exit_bid + spread / 2
    if variant == "half_spread":
        return trade.exit_bid - spread / 2
    raise UsageError(f"unknown fill variant {variant!r}")


# --- event ledger ---------------------------------------------------------------


@dataclass(frozen=True)
class EventResult:
    event_id: str
    status: Literal["resolved", "unresolved", "breached"]
    quantity: int
    variant: FillVariant
    debit: float
    gross: float | None
    fees: float
    net: float | None
    return_on_debit: float | None
    downside_bound_net: float
    promotable: bool
    breach: str | None = None


def event_result(
    trade: Trade,
    quantity: int = 1,
    variant: FillVariant = "ask_bid",
    commission: float = COMMISSION,
) -> EventResult:
    """Ledger row for one event (design 4.1).

    ``gross = q*M*(exit - entry)``, ``fees = 2*q*c``, ``net = gross - fees``,
    ``debit = q*M*entry + q*c``, ``return_on_debit = net / debit``.

    An entered call with no executable exit is kept as ``unresolved`` (or ``breached``
    for a halt or early announcement) with its full-debit loss as the downside bound.
    It is never dropped, never filled at a last price, and never promotable.
    """
    if quantity <= 0:
        raise UsageError("quantity must be positive")
    m = trade.multiplier
    entry = entry_price(trade, variant)
    debit = quantity * m * entry + quantity * commission
    out = exit_price(trade, variant)
    if not trade.resolved or out is None:
        return EventResult(
            trade.event_id,
            "breached" if trade.breach else "unresolved",
            quantity,
            variant,
            debit,
            None,
            quantity * commission,
            None,
            None,
            -debit,
            False,
            trade.breach,
        )
    gross = quantity * m * (out - entry)
    fees = 2 * quantity * commission
    net = gross - fees
    return EventResult(
        trade.event_id,
        "resolved",
        quantity,
        variant,
        debit,
        gross,
        fees,
        net,
        net / debit if debit > 0 else None,
        net,
        True,
    )


@dataclass(frozen=True)
class EventSummary:
    variant: FillVariant
    n_events: int
    n_resolved: int
    n_unresolved: int
    n_breached: int
    promotable_ids: tuple[str, ...]
    net: float
    mean_return_on_debit: float | None
    adverse_bound_net: float


def summarize_events(results: Sequence[EventResult]) -> EventSummary:
    """Summary over resolved events only, with the adverse bound beside it (OB2).

    Unresolved and breached events stay counted; ``adverse_bound_net`` adds their
    full-debit loss to the resolved net so the downside is never deleted.
    """
    resolved = [r for r in results if r.status == "resolved"]
    others = [r for r in results if r.status != "resolved"]
    net = sum(r.net or 0.0 for r in resolved)
    rets = [r.return_on_debit for r in resolved if r.return_on_debit is not None]
    return EventSummary(
        results[0].variant if results else "ask_bid",
        len(results),
        len(resolved),
        sum(1 for r in others if r.status == "unresolved"),
        sum(1 for r in others if r.status == "breached"),
        tuple(r.event_id for r in resolved if r.promotable),
        net,
        sum(rets) / len(rets) if rets else None,
        net + sum(r.downside_bound_net for r in others),
    )


# --- straddle variant -----------------------------------------------------------


@dataclass(frozen=True)
class StraddleTrade:
    """Call and put at one strike and expiry on the same event (design 5.4).

    The variant runs on the events the long-call strategy already selected, for the
    vega-only comparison: the call leg is the long-call trade, the put leg is the
    matching put quoted on the same sessions.
    """

    call: Trade
    put: Trade

    def __post_init__(self) -> None:
        if self.call.event_id != self.put.event_id:
            raise UsageError("straddle legs must belong to the same event")


def straddle_event_result(
    trade: StraddleTrade,
    quantity: int = 1,
    variant: FillVariant = "ask_bid",
    commission: float = COMMISSION,
) -> EventResult:
    """Ledger row for a straddle: the two leg rows added, four leg-sides of commission.

    Known answer (design 5.4): q=2, M=100, entry asks 6+6, exit bids 7+6, $0.65 per
    contract-side gives ``gross = 2*100*((7+6)-(6+6)) = 200``, ``fees = 4*2*0.65 = 5.20``
    and ``net = 194.80``. With every leg-side spread at 0.20, ``half_spread`` moves each
    of the four fills 0.10 against the trade, ``-2*100*4*0.10 = -80``, so net is 114.80.
    The baseline spread is already in the ask/bid fills and is not charged twice.

    If either leg has no executable exit the pair is unresolved (or breached), carries
    both legs' full debit as its downside bound and is never promotable (OB2).
    """
    legs = [event_result(t, quantity, variant, commission) for t in (trade.call, trade.put)]
    debit = sum(r.debit for r in legs)
    fees = sum(r.fees for r in legs)
    if any(r.status != "resolved" for r in legs):
        breach = next((r.breach for r in legs if r.breach), None)
        return EventResult(
            trade.call.event_id,
            "breached" if breach else "unresolved",
            quantity,
            variant,
            debit,
            None,
            fees,
            None,
            None,
            -debit,
            False,
            breach,
        )
    gross = sum(r.gross or 0.0 for r in legs)
    net = gross - fees
    return EventResult(
        trade.call.event_id,
        "resolved",
        quantity,
        variant,
        debit,
        gross,
        fees,
        net,
        net / debit if debit > 0 else None,
        net,
        True,
    )


@dataclass(frozen=True)
class VariantComparison:
    """Long call and straddle over the events both resolved."""

    event_ids: tuple[str, ...]
    call: EventSummary
    straddle: EventSummary


def compare_straddle_to_call(
    calls: Sequence[EventResult], straddles: Sequence[EventResult]
) -> VariantComparison:
    """Summaries of both structures restricted to events present in both ledgers.

    Restricting to shared event ids keeps the comparison on the same events; events
    only one structure entered are dropped from both sides here and stay in each
    ledger's own summary.
    """
    shared = {r.event_id for r in calls} & {r.event_id for r in straddles}
    ids = tuple(sorted(shared))
    return VariantComparison(
        ids,
        summarize_events([r for r in calls if r.event_id in shared]),
        summarize_events([r for r in straddles if r.event_id in shared]),
    )


# --- Greeks attribution ---------------------------------------------------------


@dataclass(frozen=True)
class Attribution:
    """Per-share attribution of observed gross P&L (design 4.1, C1)."""

    vega: float
    delta: float
    theta: float
    gamma: float
    residual: float
    observed_gross: float

    @property
    def explained(self) -> float:
        return self.vega + self.delta + self.theta + self.gamma


def attribute_gross(
    *,
    vega: float,
    delta: float,
    theta: float,
    gamma: float,
    d_iv_points: float,
    d_underlying: float,
    sessions: float,
    observed_gross: float,
) -> Attribution:
    """``vega*dIV + delta*dS + theta*dt + 0.5*gamma*dS^2``; residual is the rest.

    Vega is per IV point, theta per session. Known answer (OB9): vega 0.11, delta
    0.52, theta -0.06, gamma 0.04, IV +3, underlying +1.50, 6 sessions give vega 0.33,
    delta 0.78, theta -0.36, gamma 0.045; against gross 1.02 the residual is 0.225.
    """
    v = vega * d_iv_points
    d = delta * d_underlying
    t = theta * sessions
    g = 0.5 * gamma * d_underlying**2
    return Attribution(v, d, t, g, observed_gross - (v + d + t + g), observed_gross)


@dataclass(frozen=True)
class AttributionRow:
    """Dollar attribution for one event, tagged with its season."""

    season: str
    vega_pnl: float
    delta_pnl: float
    net_pnl: float


@dataclass(frozen=True)
class VegaShare:
    season: str
    n_events: int
    net_pnl: float
    vega_share: float | None
    delta_share: float | None
    label: str | None


def _share(season: str, rows: Sequence[AttributionRow]) -> VegaShare:
    net = sum(r.net_pnl for r in rows)
    vega = sum(r.vega_pnl for r in rows)
    delta = sum(r.delta_pnl for r in rows)
    if net <= _EPS:
        return VegaShare(season, len(rows), net, None, None, "no_positive_net")
    v_share, d_share = vega / net, delta / net
    label = "directional" if d_share > 0.5 else None
    return VegaShare(season, len(rows), net, v_share, d_share, label)


def vega_share_summary(rows: Sequence[AttributionRow]) -> dict[str, VegaShare]:
    """Share of aggregate net P&L explained by the vega term, in total and per season.

    A group whose profit is mostly delta (delta term above half of net) is labelled
    ``directional``. A group with no positive net has no share (``no_positive_net``).
    """
    out: dict[str, VegaShare] = {"all": _share("all", rows)}
    for season in sorted({r.season for r in rows}):
        out[season] = _share(season, [r for r in rows if r.season == season])
    return out


# --- portfolio layer ------------------------------------------------------------


@dataclass(frozen=True)
class PositionRecord:
    event_id: str
    status: str
    contracts: int
    committed: float
    budget: float
    net: float | None
    kelly: KellyEstimate | None = None


@dataclass(frozen=True)
class PortfolioResult:
    sleeve: float
    per_name_cap: float
    sizing: SizingMode
    variant: FillVariant
    positions: tuple[PositionRecord, ...]
    status_counts: Mapping[str, int]
    unaffordable: int
    final_cash: float
    ending_equity: float
    max_drawdown_usd: float
    max_drawdown: float
    adverse_ending_equity: float
    adverse_max_drawdown: float
    unresolved: int
    breached: int
    adverse_bound_loss: float
    max_concurrent: int
    paper_only: bool = True
    note: str = "paper sleeve only; sizes no real money"


def _order_key(t: Trade) -> tuple[date, float, str]:
    return (t.entry_date, -t.score, t.event_id)


def _bid_at(trade: Trade, day: date) -> float:
    known = [d for d in trade.marks if trade.entry_date <= d <= day]
    return trade.marks[max(known)] if known else trade.entry_bid


def run_portfolio(
    trades: Sequence[Trade],
    *,
    sleeve: float,
    per_name_cap: float = 0.05,
    sizing: SizingMode = "fixed-cap",
    kelly_fraction: float = DEFAULT_KELLY_FRACTION,
    variant: FillVariant = "ask_bid",
    commission: float = COMMISSION,
) -> PortfolioResult:
    """Spend the paper sleeve on whole contracts in date-then-score order (EO6, EO7).

    Cash freed by an exit on or before an entry date is reusable at that entry; a
    losing exit returns less than it cost and the sleeve never resets. Budget is
    ``min(cap*sleeve, cash)`` in ``fixed-cap`` mode and ``min(f*sleeve, cap*sleeve,
    cash)`` in ``kelly`` mode, so Kelly only reduces (EO18). A Kelly candidate whose
    edge is unavailable gets zero contracts, never the cap (EO19).

    Equity is cash plus open positions liquidated at the latest close bid net of the
    exit commission. The adverse curve values a position with no executable exit at
    zero from its scheduled exit date, so the downside is never smoothed away (OB2).
    """
    if sleeve <= 0:
        raise UsageError("sleeve must be positive")
    validate_per_name_cap(per_name_cap)
    if sizing not in ("fixed-cap", "kelly"):
        raise UsageError(f"unknown sizing mode {sizing!r}")

    cap_budget = per_name_cap * sleeve
    cash = sleeve
    open_pos: list[tuple[Trade, int, float]] = []  # trade, contracts, exit proceeds
    records: list[PositionRecord] = []
    held: list[tuple[Trade, int, float, float]] = []  # trade, q, cost, proceeds|nan

    def settle(day: date) -> None:
        nonlocal cash
        still: list[tuple[Trade, int, float]] = []
        for tr, q, proceeds in open_pos:
            if tr.resolved and tr.exit_on <= day:
                cash += proceeds
            else:
                still.append((tr, q, proceeds))
        open_pos[:] = still

    for tr in sorted(trades, key=_order_key):
        settle(tr.entry_date)
        cost = contract_cost(entry_price(tr, variant), tr.multiplier, commission)
        estimate: KellyEstimate | None = None
        if sizing == "kelly":
            estimate = kelly_estimate(tr.prior_returns, kelly_fraction)
            if not estimate.available:
                records.append(
                    PositionRecord(tr.event_id, "kelly_unavailable", 0, 0.0, 0.0, None, estimate)
                )
                continue
            budget = kelly_budget(
                estimate, sleeve=sleeve, per_name_cap=per_name_cap, available_cash=cash
            )
        else:
            budget = fixed_cap_budget(sleeve=sleeve, per_name_cap=per_name_cap, available_cash=cash)
        q = whole_contracts(budget, cost)
        if q == 0:
            if cost > cap_budget + _EPS:
                status = "cap_exceeded"
            elif cost > cash + _EPS:
                status = "insufficient_cash"
            else:
                status = "kelly_budget_too_small"
            records.append(PositionRecord(tr.event_id, status, 0, 0.0, budget, None, estimate))
            continue
        committed = q * cost
        cash -= committed
        out = exit_price(tr, variant)
        proceeds = (
            q * tr.multiplier * out - q * commission if out is not None and tr.resolved else 0.0
        )
        net = proceeds - committed if out is not None and tr.resolved else None
        open_pos.append((tr, q, proceeds))
        held.append((tr, q, committed, proceeds))
        records.append(PositionRecord(tr.event_id, "sized", q, committed, budget, net, estimate))
    settle(date.max)

    # equity curves on every day anything happens
    days = sorted(
        {t.entry_date for t, *_ in held}
        | {t.exit_on for t, *_ in held}
        | {t.scheduled_exit for t, *_ in held}
        | {d for t, *_ in held for d in t.marks}
    )

    def equity(day: date, adverse: bool) -> float:
        value = sleeve
        n_open = 0
        for tr, q, committed, proceeds in held:
            if tr.entry_date > day:
                continue
            value -= committed
            if tr.resolved and tr.exit_on <= day:
                value += proceeds
                continue
            n_open += 1
            if adverse and not tr.resolved and day >= tr.scheduled_exit:
                continue
            value += max(0.0, q * (tr.multiplier * _bid_at(tr, day) - commission))
        return value

    def concurrent(day: date) -> int:
        return sum(
            1 for tr, *_ in held if tr.entry_date <= day and not (tr.resolved and tr.exit_on <= day)
        )

    def drawdown(adverse: bool) -> tuple[float, float, float]:
        peak = sleeve
        worst_usd = 0.0
        worst = 0.0
        last = sleeve
        for d in days:
            e = equity(d, adverse)
            last = e
            peak = max(peak, e)
            dd = peak - e
            if dd > worst_usd:
                worst_usd = dd
            if peak > 0:
                worst = max(worst, dd / peak)
        return last, worst_usd, worst

    end_eq, dd_usd, dd = drawdown(False)
    adv_end, _, adv_dd = drawdown(True)
    counts = Counter(r.status for r in records)
    unresolved_held = [(t, q, c) for t, q, c, _ in held if not t.resolved]
    return PortfolioResult(
        sleeve=sleeve,
        per_name_cap=per_name_cap,
        sizing=sizing,
        variant=variant,
        positions=tuple(records),
        status_counts=dict(counts),
        unaffordable=counts.get("cap_exceeded", 0) + counts.get("insufficient_cash", 0),
        final_cash=cash,
        ending_equity=end_eq,
        max_drawdown_usd=dd_usd,
        max_drawdown=dd,
        adverse_ending_equity=adv_end,
        adverse_max_drawdown=adv_dd,
        unresolved=sum(1 for t, _, _ in unresolved_held if not t.breach),
        breached=sum(1 for t, _, _ in unresolved_held if t.breach),
        adverse_bound_loss=sum(c for _, _, c in unresolved_held),
        max_concurrent=max((concurrent(d) for d in days), default=0),
    )
