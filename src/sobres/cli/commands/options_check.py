"""``sobres options check``: the 12:00 and 15:00 ET exit checks of the max-ITM call (0031).

Entries are decided by the scan report at the run date's close (D13): the report is for that
day's purchases. The check decides every open paper position recorded under
``max-itm-call`` from the target and entry price saved with it: ``hold``, ``take_profit``,
``stop_loss`` or, at 15:00 on ``S-1``, ``time_exit``.

It never records a position, records a closure or sends an order: the owner records with
``options position record`` and ``close``. All the rules are in
``sobres.core.options.max_itm``; this module reads quotes and positions and renders.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from typing import Any, ClassVar, Literal

from pydantic import Field

from sobres.cli.commands.options import NOT_A_BROKER, OptionsTable
from sobres.cli.context import Context
from sobres.core.errors import SobresError
from sobres.core.options.calendar import (
    NEW_YORK,
    SessionCalendar,
    nyse_calendar,
    reaction_session,
)
from sobres.core.options.eligibility import event_as_of
from sobres.core.options.max_itm import decide, levels, stale
from sobres.core.options.models import EarningsEventVersion
from sobres.core.options.tracker import open_at, parse_contract
from sobres.data.options.base import RequestBudget
from sobres.data.options.research import group_versions
from sobres.data.storage.base import PaperPositionRecord
from sobres.registry import Params, register

STRATEGY = "max-itm-call"
CHECK_TIMES: dict[str, time] = {"12:00": time(12, 0), "15:00": time(15, 0)}
EVENT_WINDOW = (timedelta(days=30), timedelta(days=120))
"""How far before and after a position's entry its earnings event is looked for."""

COLUMNS = [
    "ticker", "contract", "position", "action", "reason", "entry_price", "target",
    "take_profit", "stop", "mid", "quoted_at", "age_min", "stale",
]  # fmt: skip

_AT = (
    "The check: 12:00 or 15:00 New York time; at 15:00 on S-1 every position still held "
    "exits on time. No default: the two times are the owner's (0031 D8)."
)
_AS_OF = "The session checked. Default: today in New York; a non-session exits 0 and says so."


class OptionsCheckParams(Params):
    at: Literal["12:00", "15:00"] = Field(description=_AT)
    as_of: date | None = Field(default=None, description=_AS_OF)


class OptionsCheckTable(OptionsTable):
    column_kinds: ClassVar[dict[str, str]] = {
        "ticker": "text",
        "contract": "text",
        "position": "text",
        "action": "text",
        "reason": "text",
        "entry_price": "price",
        "target": "price",
        "take_profit": "price",
        "stop": "price",
        "mid": "price",
        "quoted_at": "text",
        "age_min": "value",
        "stale": "text",
    }
    session: str
    at: str
    is_session: bool = True

    def header_lines(self) -> list[str]:
        if not self.is_session:
            return [f"options check {self.session} {self.at} ET: not an NYSE session"]
        counts: dict[str, int] = {}
        for row in self.rows:
            counts[str(row["action"])] = counts.get(str(row["action"]), 0) + 1
        summary = ", ".join(f"{k} {v}" for k, v in sorted(counts.items())) or "no open positions"
        return [f"options check {self.session} {self.at} ET: {summary}", *super().header_lines()]


def _quote_fields(obs: Any, at: datetime) -> dict[str, Any]:
    """When the quote was taken and its age at the check, in minutes (0031 MX11)."""
    if obs is None:
        return {"quoted_at": None, "age_min": None, "stale": "stale"}
    quoted_at = obs.quote.quoted_at
    return {
        "quoted_at": quoted_at.astimezone(NEW_YORK).isoformat(timespec="minutes"),
        "age_min": round((at - quoted_at).total_seconds() / 60.0, 1),
        "stale": "stale" if stale(quoted_at, at) else None,
    }


def _event(ctx: Context, pos: PaperPositionRecord, now: datetime) -> EarningsEventVersion | None:
    found = ctx.earnings_source().events(
        pos.entry_session - EVENT_WINDOW[0],
        pos.entry_session + EVENT_WINDOW[1],
        tickers=[pos.security_id],
    )
    mine = [v for v in found if v.fiscal_quarter == pos.fiscal_quarter]
    versions = group_versions(mine)
    return None if not versions else event_as_of(next(iter(versions.values())), now)


def _vendor_id(ctx: Context, pos: PaperPositionRecord, session: date) -> str | None:
    """The position's contract at the options provider, found by expiry, right and strike."""
    held = parse_contract(pos.contract_id)
    if held is None:
        return None
    listed = ctx.options_source().contracts(
        pos.security_id,
        session,
        expiry_from=held.expiry,
        expiry_to=held.expiry,
        strike_min=held.strike,
        strike_max=held.strike,
    )
    for c in listed:
        if c.right == held.right and c.expiry == held.expiry and c.strike == held.strike:
            return str(c.vendor_id)
    return None


def _not_managed_reason(pos: PaperPositionRecord) -> str:
    if pos.strategy is None and pos.target_price is None:
        return "recorded before 0031"
    if pos.strategy != STRATEGY:
        return "recorded with --strategy none"
    if pos.target_price is None:
        return "no target price saved"
    return "no target above the entry price"


def _exit_rows(
    ctx: Context,
    calendar: SessionCalendar,
    today: date,
    at: datetime,
    check: str,
    budget: RequestBudget,
) -> list[dict[str, Any]]:
    now = ctx.clock()
    rows: list[dict[str, Any]] = []
    positions = [
        pos
        for pos in ctx.storage.paper_positions.list()
        if open_at(pos.entry_session, pos.state, pos.exit_session, today)
    ]
    for pos in positions:
        row: dict[str, Any] = {k: None for k in COLUMNS}
        row.update(
            ticker=pos.security_id,
            contract=pos.contract_id,
            entry_price=pos.entry_price,
            target=pos.target_price,
            position=pos.id,
        )
        lv = None if pos.target_price is None else levels(pos.target_price, pos.entry_price)
        if pos.strategy != STRATEGY or lv is None:
            row.update(action="not_managed", reason=_not_managed_reason(pos))
            rows.append(row)
            continue
        row.update(take_profit=lv.take_profit, stop=lv.stop)
        try:
            event = _event(ctx, pos, now)
            # without an event (the calendar dropped it), the recorded exit deadline stands in
            last = (
                pos.exit_deadline
                if event is None
                else calendar.session_before(reaction_session(calendar, event), 1)
            )
            vendor = _vendor_id(ctx, pos, today)
            batch = None if vendor is None else ctx.options_source().quote_at([vendor], at, budget)
            obs = None if batch is None else next(iter(batch.observations), None)
        except SobresError as exc:
            ctx.log.warning("options.check_failed", ticker=pos.security_id, error=str(exc))
            row.update(action="hold", reason=f"provider error: {exc}")
            rows.append(row)
            continue
        mid = None if obs is None else (obs.quote.bid + obs.quote.ask) / 2.0
        final = today > last or (today == last and check == "15:00")
        decision = decide(lv, mid, final_check=final)
        row.update(_quote_fields(obs, at))
        row.update(action=decision.action, mid=mid)
        if decision.overshoot:
            row["reason"] = f"overshoot {decision.overshoot:.2f}"
        elif mid is None:
            row["reason"] = "no_quote"
        rows.append(row)
    return rows


@register(
    "options.check",
    "The 12:00 and 15:00 ET exit checks of the max in-the-money call: hold or exit each open "
    "paper position at its take-profit, stop or time exit. Entries are the scan report's, at "
    "the close. Decides only; never records a position or sends an order. Research only.",
    result=OptionsCheckTable,
    uses_providers=True,
    long_running=True,
    example="options check --at 12:00",
)
def options_check(p: OptionsCheckParams, ctx: Context) -> OptionsCheckTable:
    now = ctx.clock()
    today = p.as_of or now.astimezone(NEW_YORK).date()
    calendar = nyse_calendar(range(today.year - 1, today.year + 2))
    parameters: dict[str, Any] = {"session": today.isoformat(), "at": p.at}
    if not calendar.is_session(today):
        return OptionsCheckTable(
            rows=[],
            columns=COLUMNS,
            parameters=parameters,
            notes=[f"{today.isoformat()} is not an NYSE session: nothing to check"],
            session=today.isoformat(),
            at=p.at,
            is_session=False,
        )
    at = datetime.combine(today, CHECK_TIMES[p.at], tzinfo=NEW_YORK)
    ctx.options_source().capabilities.require("intraday")
    rows = _exit_rows(ctx, calendar, today, at, p.at, ctx.request_budget())
    stale_rows = [r["ticker"] for r in rows if r.get("stale")]
    notes = [
        NOT_A_BROKER,
        "decides only: record an exit with `options position close`; entries are the scan "
        "report's candidates, bought at the report's close",
        "levels are fixed at entry: take-profit at 75% of the projected profit, stop at a "
        "30% loss, time exit at 15:00 ET on S-1 (0031 D7)",
    ]
    if stale_rows:
        ctx.log.warning(
            "options.stale_quotes", at=at.isoformat(), tickers=",".join(sorted(stale_rows))
        )
        notes.append(
            "quotes more than 15 minutes old at the check time are labelled stale: "
            + ", ".join(sorted(set(stale_rows)))
        )
    return OptionsCheckTable(
        rows=rows,
        columns=COLUMNS,
        parameters=parameters,
        notes=notes,
        session=today.isoformat(),
        at=p.at,
    )
