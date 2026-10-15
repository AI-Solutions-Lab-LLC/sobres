"""``sobres options check``: the 12:00 and 15:00 ET checks of the max-ITM call (0031 design 7).

At 12:00 the check lists every event whose entry session ``S-9`` is today, from the same
membership rule as the scan report run for ``S-10`` (so it needs no saved report), and
decides ``enter`` or ``skip`` on live quotes. At either time it decides every open paper
position recorded under ``max-itm-call`` from the target and entry price saved with it.

It never records a position, records a closure or sends an order: the owner records with
``options position record`` and ``close``. All the rules are in
``sobres.core.options.max_itm``; this module reads quotes and positions and renders.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Any, ClassVar, Literal

from pydantic import Field, model_validator

from sobres.cli.commands.options import NOT_A_BROKER, IndexName, OptionsTable
from sobres.cli.commands.options_scan_report import (
    OptionsScanReportParams,
    OptionsScanReportTable,
    scan_report,
)
from sobres.cli.context import Context
from sobres.core.errors import SobresError
from sobres.core.options.calendar import (
    NEW_YORK,
    SessionCalendar,
    nyse_calendar,
    reaction_session,
)
from sobres.core.options.eligibility import event_as_of
from sobres.core.options.max_itm import (
    GATED_GROUPS,
    Quote,
    decide,
    entry_decision,
    levels,
    stale,
)
from sobres.core.options.models import EarningsEventVersion
from sobres.core.options.scan_report import SPREAD_WIDE
from sobres.core.options.tracker import open_at, parse_contract
from sobres.data.options.base import RequestBudget
from sobres.data.options.research import group_versions
from sobres.data.storage.base import PaperPositionRecord
from sobres.registry import Params, TickerList, register

STRATEGY = "max-itm-call"
CHECK_TIMES: dict[str, time] = {"12:00": time(12, 0), "15:00": time(15, 0)}
EVENT_WINDOW = (timedelta(days=30), timedelta(days=120))
"""How far before and after a position's entry its earnings event is looked for."""

COLUMNS = [
    "kind", "ticker", "contract", "action", "reason", "group", "mid", "ask", "entry_price",
    "take_profit", "stop", "target", "quoted_at", "delay_min", "stale", "position",
]  # fmt: skip

_AT = (
    "The check: 12:00 (entries for events whose S-9 is today, and exits) or 15:00 (exits; on "
    "S-1 the time exit). New York time. No default: the two times are the owner's (0031 D8)."
)
_AS_OF = "The session checked. Default: today in New York; a non-session exits 0 and says so."
_TICKERS = "Restrict entries to these tickers. Default: every name the index admits."
_INDEX = (
    "Index the entry candidates come from. Default nyse-nasdaq: every common stock with a "
    "primary NYSE or NASDAQ listing (0031)."
)


class OptionsCheckParams(Params):
    at: Literal["12:00", "15:00"] = Field(description=_AT)
    as_of: date | None = Field(default=None, description=_AS_OF)
    tickers: TickerList | None = Field(default=None, description=_TICKERS)
    index: IndexName = Field(default="nyse-nasdaq", description=_INDEX)
    cap_min: float | None = Field(
        default=None, gt=0, description="Smallest market cap for entries, USD. Default none."
    )
    cap_max: float | None = Field(
        default=None, gt=0, description="Largest market cap for entries, USD. Default none."
    )

    @model_validator(mode="after")
    def _band(self) -> OptionsCheckParams:
        if self.cap_min is not None and self.cap_max is not None and self.cap_max < self.cap_min:
            raise ValueError("--cap-max must not be below --cap-min")
        return self


class OptionsCheckTable(OptionsTable):
    column_kinds: ClassVar[dict[str, str]] = {
        "kind": "text",
        "ticker": "text",
        "contract": "text",
        "action": "text",
        "reason": "text",
        "group": "text",
        "mid": "price",
        "ask": "price",
        "entry_price": "price",
        "take_profit": "price",
        "stop": "price",
        "target": "price",
        "quoted_at": "text",
        "delay_min": "value",
        "stale": "text",
        "position": "text",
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
        summary = ", ".join(f"{k} {v}" for k, v in sorted(counts.items())) or "nothing to decide"
        return [f"options check {self.session} {self.at} ET: {summary}", *super().header_lines()]


@dataclass(frozen=True)
class Candidate:
    """An event whose entry session is today, as the ``S-10`` scan report saw it."""

    ticker: str
    itm: str | None
    otm: str | None
    target: float | None
    scan_reason: str | None
    """Why the scan did not make it a candidate (its Exclude Reason), or None."""


def _candidates(ctx: Context, scan_day: date, p: OptionsCheckParams) -> list[Candidate]:
    """The ``S-10`` scan report's rows (0031 design 7): the same membership, no saved file."""
    report = scan_report(
        OptionsScanReportParams(
            as_of=scan_day,
            index=p.index,
            tickers=p.tickers,
            cap_min=p.cap_min,
            cap_max=p.cap_max,
        ),
        ctx,
    )
    assert isinstance(report, OptionsScanReportTable)
    found: list[Candidate] = []
    for row, detail in zip(report.rows, report.details, strict=True):
        groups = detail.get("groups") or {}
        buy = detail.get("buy")
        candidate = bool(buy and buy.get("candidate"))
        found.append(
            Candidate(
                ticker=str(row["Ticker"]),
                itm=(groups.get("Largest ITM") or {}).get("contract_id"),
                otm=(groups.get("Smallest OTM") or {}).get("contract_id"),
                target=None if not buy else buy.get("target_price"),
                scan_reason=None if candidate else (row.get("Exclude Reason") or "No Strike"),
            )
        )
    return found


def _quotes(
    ctx: Context, ids: Sequence[str], at: datetime, budget: RequestBudget
) -> dict[str, Any]:
    """``quote_at`` per contract id, keyed by id; an id with no quote is absent."""
    wanted = [i for i in ids if i]
    if not wanted:
        return {}
    batch = ctx.options_source().quote_at(wanted, at, budget)
    return {o.quote.contract_id: o for o in batch.observations}


def _quote_fields(obs: Any, at: datetime) -> dict[str, Any]:
    if obs is None:
        return {"quoted_at": None, "delay_min": None, "stale": "stale"}
    quoted_at = obs.quote.quoted_at
    return {
        "quoted_at": quoted_at.astimezone(NEW_YORK).isoformat(timespec="minutes"),
        "delay_min": round((at - quoted_at).total_seconds() / 60.0, 1),
        "stale": "stale" if stale(quoted_at, at) else None,
    }


def _entry_rows(
    ctx: Context, candidates: Sequence[Candidate], at: datetime, budget: RequestBudget
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    live = _quotes(
        ctx, [x for c in candidates if not c.scan_reason for x in (c.itm, c.otm) if x], at, budget
    )
    for c in candidates:
        row: dict[str, Any] = {k: None for k in COLUMNS}
        row.update(kind="entry", ticker=c.ticker, contract=c.itm, target=c.target)
        if c.scan_reason is not None:
            wide = f"{SPREAD_WIDE}: "
            reason = "spread_wide" if wide in c.scan_reason else "excluded"
            row.update(action="skip", reason=reason, group=c.scan_reason)
            rows.append(row)
            continue
        ids = {"Largest ITM": c.itm, "Smallest OTM": c.otm}
        quotes: dict[str, Quote | None] = {}
        for group in GATED_GROUPS:
            obs = live.get(ids[group] or "")
            quotes[group] = None if obs is None else (obs.quote.bid, obs.quote.ask)
        decision = entry_decision(c.target, quotes)
        row.update(_quote_fields(live.get(c.itm or ""), at))
        row.update(
            action=decision.action,
            reason=decision.reason,
            group=decision.group,
            mid=decision.mid,
            ask=decision.ask,
        )
        if decision.levels is not None:
            row.update(
                entry_price=decision.levels.entry,
                take_profit=decision.levels.take_profit,
                stop=decision.levels.stop,
            )
        rows.append(row)
    return rows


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
            kind="exit",
            ticker=pos.security_id,
            contract=pos.contract_id,
            entry_price=pos.entry_price,
            target=pos.target_price,
            position=pos.id,
        )
        lv = None if pos.target_price is None else levels(pos.target_price, pos.entry_price)
        if pos.strategy != STRATEGY or lv is None:
            reason = (
                "recorded before 0031"
                if pos.strategy is None and pos.target_price is None
                else "no target above the entry price"
                if pos.target_price is not None
                else "no target price saved"
            )
            row.update(action="not_managed", reason=reason)
            rows.append(row)
            continue
        row.update(take_profit=lv.take_profit, stop=lv.stop)
        try:
            event = _event(ctx, pos, now)
            last = (
                pos.exit_deadline
                if event is None
                else calendar.session_before(reaction_session(calendar, event), 1)
            )
            vendor = _vendor_id(ctx, pos, today)
            obs = None if vendor is None else _quotes(ctx, [vendor], at, budget).get(vendor)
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
    "The 12:00 and 15:00 ET checks of the max in-the-money call: enter or skip the events "
    "whose entry session is today, and hold or exit each open paper position. Decides only; "
    "never records a position or sends an order. Research only.",
    result=OptionsCheckTable,
    uses_providers=True,
    long_running=True,
    example="options check --at 12:00",
)
def options_check(p: OptionsCheckParams, ctx: Context) -> OptionsCheckTable:
    now = ctx.clock()
    today = p.as_of or now.astimezone(NEW_YORK).date()
    calendar = nyse_calendar(range(today.year - 1, today.year + 2))
    parameters: dict[str, Any] = {"session": today.isoformat(), "at": p.at, "index": p.index}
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
    budget = ctx.request_budget()
    ctx.options_source().capabilities.require("intraday")
    rows: list[dict[str, Any]] = []
    if p.at == "12:00":
        scan_day = calendar.session_before(today, 1)
        parameters["scan_date"] = scan_day.isoformat()
        rows += _entry_rows(ctx, _candidates(ctx, scan_day, p), at, budget)
    rows += _exit_rows(ctx, calendar, today, at, p.at, budget)
    stale_rows = [r["ticker"] for r in rows if r.get("stale")]
    notes = [
        NOT_A_BROKER,
        "decides only: record an entry with `options position record` and an exit with "
        "`options position close`",
        "levels are fixed at entry: take-profit at 75% of the projected profit, stop at a "
        "30% loss, time exit at 15:00 ET on S-1 (0031 D7)",
    ]
    if stale_rows:
        ctx.log.warning(
            "options.stale_quotes", at=at.isoformat(), tickers=",".join(sorted(stale_rows))
        )
        notes.append(
            "quotes more than 15 minutes from the check time are labelled stale: "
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
