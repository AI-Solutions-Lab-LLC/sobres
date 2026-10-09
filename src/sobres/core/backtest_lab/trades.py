"""Trade and event outcomes every strategy returns (0030 design 4, 10).

Costs follow 0018: ``M = 100`` shares per contract and ``$0.65`` per contract side.
For one contract bought at ``a`` and sold at ``b``:
``pnl = M * (b - a) - 2c`` and ``return_on_debit = pnl / (M * a + c)``.
Known answer (0018 OB1): a = 2.40, b = 3.10, c = 0.65 gives pnl = 68.70 and
return 68.70 / 240.65 = 0.28548 per contract.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date
from typing import Literal

MULTIPLIER = 100
COMMISSION = 0.65

Status = Literal["resolved", "unresolved", "excluded"]


@dataclass(frozen=True)
class TradeRecord:
    """One leg of one event: a contract (or a share lot) bought and sold."""

    event_id: str
    ticker: str
    release: date
    season: str
    leg: str
    instrument_id: str
    cutoff: date
    entry_date: date | None
    exit_date: date | None
    entry_price: float | None
    exit_price: float | None
    fees: float
    net_pnl: float | None
    return_on_debit: float | None
    exit_rule: str | None
    status: Status
    reason: str | None = None
    target_price: float | None = None
    debit: float | None = None


@dataclass(frozen=True)
class EventOutcome:
    """What one event contributed. ``return_on_debit`` is debit weighted over its legs."""

    event_id: str
    ticker: str
    release: date
    season: str
    entry_date: date | None
    status: Status
    reason: str | None
    trades: tuple[TradeRecord, ...] = field(default_factory=tuple)
    sector: str | None = None

    @property
    def net_pnl(self) -> float | None:
        if self.status != "resolved":
            return None
        return sum(t.net_pnl or 0.0 for t in self.trades if t.status == "resolved")

    @property
    def debit(self) -> float | None:
        if self.status != "resolved":
            return None
        return sum(t.debit or 0.0 for t in self.trades if t.status == "resolved")

    @property
    def return_on_debit(self) -> float | None:
        pnl, debit = self.net_pnl, self.debit
        if pnl is None or not debit:
            return None
        return pnl / debit


def option_trade_pnl(entry: float, exit_: float, contracts: int = 1) -> tuple[float, float, float]:
    """``(net_pnl, fees, debit)`` for ``contracts`` calls bought at ``entry`` sold at ``exit_``."""
    fees = 2 * COMMISSION * contracts
    pnl = MULTIPLIER * contracts * (exit_ - entry) - fees
    debit = MULTIPLIER * contracts * entry + COMMISSION * contracts
    return pnl, fees, debit


def combine(
    event_id: str,
    ticker: str,
    release: date,
    season: str,
    trades: Sequence[TradeRecord],
    sector: str | None = None,
) -> EventOutcome:
    """An event is resolved only when every traded leg resolved (0018 OB2)."""
    traded = [t for t in trades if t.status != "excluded"]
    entry = min((t.entry_date for t in traded if t.entry_date), default=None)
    if not traded:
        reason: str | None = next((t.reason for t in trades if t.reason), "no_leg")
        return EventOutcome(event_id, ticker, release, season, None, "excluded", reason,
                            tuple(trades), sector)  # fmt: skip
    if any(t.status == "unresolved" for t in traded):
        reason = next((t.reason for t in traded if t.status == "unresolved"), None)
        return EventOutcome(event_id, ticker, release, season, entry, "unresolved", reason,
                            tuple(trades), sector)  # fmt: skip
    return EventOutcome(event_id, ticker, release, season, entry, "resolved", None,
                        tuple(trades), sector)  # fmt: skip
