"""``sobres options position tracker``: the owner's Position Tracker workbook (0029).

An adapter only. For each paper position open at the run date ``R`` it fetches the
underlying's closes, the position's earnings event, ex-dividend dates and the held
contract's closing quote at ``R``, then hands the numbers to
``sobres.core.options.tracker``. With ``--out`` it writes ``<DIR>/<R> - Position
Tracker.xlsx`` from the bundled template.

It also computes the two IVs ``options position record`` saves with a new position
(``entry_ivs``), so a recorded position and a pre-0029 one get the same numbers.

Research only. Nothing here records, closes or changes a position, or places an order.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, ClassVar

from pydantic import Field, model_validator

from sobres.cli.commands.options import (
    NOT_A_BROKER,
    OptionsTable,
    _progress,
    _short,
)
from sobres.cli.commands.options_scan_report import (
    DIVIDEND_HISTORY_DAYS,
    RateBlock,
    _history,
    _mid,
    _rate_block,
)
from sobres.cli.context import Context
from sobres.cli.excel import (
    POSITION_TRACKER,
    TRACKER_COLUMNS,
    refuse_existing,
    utc_stamp,
    workbook_name,
    write_workbook,
)
from sobres.core.errors import ProviderError, SobresError
from sobres.core.options.calendar import (
    NEW_YORK,
    REPORT_OFFSET,
    SessionCalendar,
    last_closed_session,
    nyse_calendar,
    reaction_session,
    release_date,
)
from sobres.core.options.eligibility import event_as_of
from sobres.core.options.evaluation import DEFAULT_REGIME_START
from sobres.core.options.max_itm import target_price
from sobres.core.options.models import DividendSchedule, EarningsEventVersion
from sobres.core.options.pricing import year_fraction
from sobres.core.options.scan_report import (
    INVALID_TARGET_IV,
    NO_QUOTE,
    PROVIDER_ERROR,
    TARGET_OFFSET,
    describe,
    dividend_check,
)
from sobres.core.options.tracker import (
    HeldContract,
    PositionIvs,
    current_iv,
    open_at,
    parse_contract,
    purchase_ivs,
    tracker_sort_key,
)
from sobres.data.options.base import RequestBudget
from sobres.data.options.research import group_versions
from sobres.data.storage.base import PaperPositionRecord
from sobres.registry import Params, register

WORKBOOK_TITLE = "Position Tracker"
EVENT_LOOKBACK_DAYS = 30
EVENT_LOOKAHEAD_DAYS = 120
"""Calendar days around a position's entry searched for its quarter's release."""
UNPARSED_CONTRACT = "IV Unavailable"
NO_EVENT = "No Event"
"""``position record`` found no earnings event for the position's quarter (0031)."""

_AS_OF = (
    "Run date: the session whose close prices the open positions. Default: the most recent "
    "NYSE session whose regular close has passed in New York. Must be a session and not in "
    "the future."
)
_OUT = (
    "Directory to write '<run date> - Position Tracker.xlsx' into, filled from the owner's "
    "Position Tracker template. Default none: nothing is written, the result only goes to "
    "stdout. The directory is created if missing."
)
_OVERWRITE = (
    "Replace the run date's file if it exists. Default off: an existing file is never "
    "replaced, and the run stops with exit 2. Requires --out."
)


class OptionsPositionTrackerParams(Params):
    as_of: date | None = Field(default=None, description=_AS_OF)
    out: Path | None = Field(default=None, description=_OUT)
    overwrite: bool = Field(default=False, description=_OVERWRITE)

    @model_validator(mode="after")
    def _tracker_rules(self) -> OptionsPositionTrackerParams:
        if self.overwrite and self.out is None:
            raise ValueError("--overwrite requires --out")
        if self.as_of is not None:
            calendar = nyse_calendar(range(self.as_of.year - 1, self.as_of.year + 2))
            if not calendar.is_session(self.as_of):
                raise ValueError(f"--as-of {self.as_of} is not an NYSE session; pass a trading day")
            if self.as_of > datetime.now(NEW_YORK).date():
                raise ValueError(f"--as-of {self.as_of} is in the future")
        return self


class OptionsPositionTrackerTable(OptionsTable):
    column_kinds: ClassVar[dict[str, str]] = {
        "Ticker": "text",
        "Last Closing Price": "price",
        "Earnings Date": "text",
        "Before Open/ After Close": "text",
        "Call Description": "text",
        "Purchase Price": "price",
        "IV at Purchase": "value",
        "Target IV": "value",
        "Current Price": "price",
        "Current IV": "value",
        "IV Source": "text",
        "Notes": "text",
    }
    run_date: str
    details: list[dict[str, Any]] = Field(default_factory=list)
    file: str | None = None
    empty: bool = False

    def header_lines(self) -> list[str]:
        lines = [f"position tracker {self.run_date}: {len(self.rows)} open position(s)"]
        if self.file is not None:
            lines.append(f"wrote {self.file} ({len(self.rows)} open positions)")
        if self.empty:
            lines.append(f"no open paper positions on {self.run_date}")
        return [*lines, *super().header_lines()]


# --------------------------------------------------------------------------- #
# Fetching
# --------------------------------------------------------------------------- #


@dataclass
class _Sources:
    """The ports one run reads, built once."""

    ctx: Context
    calendar: SessionCalendar
    rates: RateBlock
    regime_start: date
    budget: RequestBudget
    options: Any = None
    earnings: Any = None
    dividends: Any = None
    closes: dict[str, dict[date, float]] = field(default_factory=dict)

    def options_source(self) -> Any:
        if self.options is None:
            self.options = self.ctx.options_source()
        return self.options

    def earnings_source(self) -> Any:
        if self.earnings is None:
            self.earnings = self.ctx.earnings_source()
        return self.earnings

    def closes_of(self, ticker: str, end: date) -> dict[date, float]:
        if ticker not in self.closes:
            start = self.regime_start - timedelta(days=30)
            self.closes[ticker] = dict(self.ctx.underlying_closes(ticker, start, end))
        return self.closes[ticker]

    def schedule(self, ticker: str, on: date) -> DividendSchedule | None:
        if self.dividends is None:
            self.dividends = self.ctx.dividend_source()
        try:
            found: DividendSchedule = self.dividends.ex_dividends(
                ticker, on - timedelta(days=DIVIDEND_HISTORY_DAYS), on
            )
        except SobresError as exc:
            self.ctx.log.warning("tracker.dividends_unavailable", ticker=ticker, error=str(exc))
            return None
        return found


def _cutoff(calendar: SessionCalendar, day: date, now: datetime) -> datetime:
    """Event versions as known now, never before ``day``'s close (as the scan report)."""
    return max(calendar.close_at(day), now)


def _event(
    src: _Sources, pos: PaperPositionRecord, run: date, now: datetime
) -> EarningsEventVersion | None:
    """The position's quarter's latest event version known at the run (design 4)."""
    return _event_for(src, pos.security_id, pos.fiscal_quarter, pos.entry_session, run, now)


def _event_for(
    src: _Sources, ticker: str, quarter: str, around: date, run: date, now: datetime
) -> EarningsEventVersion | None:
    """``ticker``'s ``quarter`` event near ``around``: its latest version known at ``run``."""
    found = src.earnings_source().events(
        around - timedelta(days=EVENT_LOOKBACK_DAYS),
        around + timedelta(days=EVENT_LOOKAHEAD_DAYS),
        tickers=[ticker],
    )
    mine = [v for v in found if v.fiscal_quarter == quarter]
    versions = group_versions(mine)
    if not versions:
        return None
    return event_as_of(next(iter(versions.values())), _cutoff(src.calendar, run, now))


def _ramp_at(
    src: _Sources, ticker: str, entry: date, now: datetime, closes: dict[date, float],
    schedule: DividendSchedule | None,
) -> Any:  # fmt: skip
    """0028's ramp history as of the entry session: prior events reacting by ``entry``."""
    history = src.earnings_source().events(src.regime_start, entry, tickers=[ticker])
    priors: list[EarningsEventVersion] = []
    for versions in group_versions(history).values():
        known = event_as_of(versions, _cutoff(src.calendar, entry, now))
        if (
            known is None
            or known.status != "confirmed"
            or known.time_uncertain
            or reaction_session(src.calendar, known) > entry
        ):
            continue
        priors.append(known)
    _, ramp = _history(
        ticker,
        priors,
        entry,
        src.regime_start,
        src.calendar,
        closes,
        schedule,
        src.rates,
        src.options_source(),
        src.budget,
    )
    return ramp


def _entry_ivs(
    src: _Sources,
    ticker: str,
    held: HeldContract,
    entry: date,
    entry_price: float,
    now: datetime,
) -> PositionIvs:
    """IV at purchase and Target IV at the entry session (design 5)."""
    closes = src.closes_of(ticker, entry)
    spot = closes.get(entry)
    if spot is None:
        return PositionIvs(None, None, PROVIDER_ERROR)
    schedule = src.schedule(ticker, entry)
    check = dividend_check(schedule, entry, held.expiry)
    if check.reason is not None:
        return PositionIvs(None, None, check.reason)
    ramp = _ramp_at(src, ticker, entry, now, closes, schedule)
    return purchase_ivs(
        entry_price=entry_price,
        spot=spot,
        strike=held.strike,
        years=year_fraction(src.calendar, entry, held.expiry),
        rate=src.rates.at(entry),
        dividend=check,
        ramp=ramp,
    )


def _sources(ctx: Context, run: date, regime_start: date) -> _Sources:
    calendar = nyse_calendar(range(min(regime_start.year, run.year) - 1, run.year + 2))
    return _Sources(
        ctx=ctx,
        calendar=calendar,
        rates=_rate_block(None, run, regime_start, ctx),
        regime_start=regime_start,
        budget=ctx.request_budget(),
    )


def entry_ivs(
    ctx: Context, ticker: str, contract_id: str, entry: date, entry_price: float
) -> PositionIvs:
    """What ``options position record`` saves (0029 PT3). Never raises for a data problem:
    a provider, rate or quote failure gives empty IVs and the reason, so recording never
    depends on a provider."""
    held = parse_contract(contract_id)
    if held is None or held.right != "C":
        return PositionIvs(None, None, UNPARSED_CONTRACT)
    try:
        src = _sources(ctx, entry, DEFAULT_REGIME_START)
        return _entry_ivs(src, ticker, held, entry, entry_price, ctx.clock())
    except SobresError as exc:
        ctx.log.warning("position.ivs_unavailable", ticker=ticker, error=str(exc))
        return PositionIvs(None, None, PROVIDER_ERROR)


def strategy_target(
    ctx: Context, ticker: str, quarter: str, contract_id: str, entry: date
) -> tuple[float | None, str | None]:
    """The 0031 target price ``position record`` saves for a ``max-itm-call`` position.

    0028's Target Call Price of the held call as the scan report computed it: the call's
    closing mid at the scan date (``S-10``), its IV plus the median prior ramp, valued at
    ``S-1`` with the spot held at the scan date's close. Like ``entry_ivs`` it never raises
    for a data problem: it returns no target and the reason, and recording goes ahead.
    """
    held = parse_contract(contract_id)
    if held is None or held.right != "C":
        return None, UNPARSED_CONTRACT
    try:
        now = ctx.clock()
        src = _sources(ctx, entry, DEFAULT_REGIME_START)
        event = _event_for(src, ticker, quarter, entry, entry, now)
        if event is None:
            return None, NO_EVENT
        reaction = reaction_session(src.calendar, event)
        scan = src.calendar.session_before(reaction, REPORT_OFFSET)
        target_day = src.calendar.session_before(reaction, TARGET_OFFSET)
        vendor = _vendor_id(src, ticker, held, scan)
        quote = None if vendor is None else _quote(src, vendor, scan)
        mid = _mid(quote)
        if mid is None:
            return None, NO_QUOTE
        ivs = _entry_ivs(src, ticker, held, scan, mid, now)
        spot = src.closes_of(ticker, scan).get(scan)
        if ivs.target_iv is None or spot is None:
            return None, ivs.note or PROVIDER_ERROR
        price = target_price(
            spot=spot,
            strike=held.strike,
            years_target=year_fraction(src.calendar, target_day, held.expiry),
            rate=src.rates.at(scan),
            target_iv=ivs.target_iv,
        )
        return price, None if price is not None else INVALID_TARGET_IV
    except SobresError as exc:
        ctx.log.warning("position.target_unavailable", ticker=ticker, error=str(exc))
        return None, PROVIDER_ERROR


# --------------------------------------------------------------------------- #
# The command
# --------------------------------------------------------------------------- #


def _vendor_id(src: _Sources, ticker: str, held: HeldContract, run: date) -> str | None:
    """The held contract's id at the options provider, found by expiry and strike."""
    listed = src.options_source().contracts(
        ticker,
        run,
        expiry_from=held.expiry,
        expiry_to=held.expiry,
        strike_min=held.strike,
        strike_max=held.strike,
    )
    for c in listed:
        if c.right == held.right and c.expiry == held.expiry and c.strike == held.strike:
            return str(c.vendor_id)
    return None


def _quote(src: _Sources, vendor: str, run: date) -> Any:
    """The held contract's closing quote at ``run``, or None."""
    batch = src.options_source().eod_quotes([vendor], run, src.budget)
    if batch.checkpoint is not None:
        raise ProviderError(batch.checkpoint.reason, provider="options")
    return next((o.quote for o in batch.observations if o.quote.contract_id == vendor), None)


def _row(
    src: _Sources, pos: PaperPositionRecord, run: date, now: datetime
) -> tuple[dict[str, Any], dict[str, Any], date | None]:
    ticker = pos.security_id
    notes: list[str] = []
    row: dict[str, Any] = {c: None for c in TRACKER_COLUMNS}
    row["Ticker"] = ticker
    row["Purchase Price"] = pos.entry_price
    held = parse_contract(pos.contract_id)
    closes = src.closes_of(ticker, run)
    close = closes.get(run)
    row["Last Closing Price"] = close
    if close is None:
        notes.append(PROVIDER_ERROR)
    event = _event(src, pos, run, now)
    released = None
    if event is not None:
        released = release_date(event)
        row["Earnings Date"] = released.isoformat()
        row["Before Open/ After Close"] = "BO" if event.session == "BMO" else "AC"

    source = "recorded"
    ivs = PositionIvs(pos.iv_at_purchase, pos.target_iv, pos.iv_note)
    if held is None:
        notes.append(UNPARSED_CONTRACT)
    else:
        row["Call Description"] = describe(ticker, held.expiry, held.strike)
        if pos.iv_at_purchase is None and pos.target_iv is None and pos.iv_note is None:
            # recorded before 0029: compute at the entry session, never write back (PT4)
            source = "computed"
            ivs = _entry_ivs(src, ticker, held, pos.entry_session, pos.entry_price, now)
        vendor = _vendor_id(src, ticker, held, run)
        quote = None
        if vendor is not None:
            quote = _quote(src, vendor, run)
        mid = _mid(quote)
        if mid is None:
            notes.append(NO_QUOTE)
        else:
            row["Current Price"] = mid
            if close is not None:
                check = dividend_check(src.schedule(ticker, run), run, held.expiry)
                iv, reason = current_iv(
                    mid=mid,
                    spot=close,
                    strike=held.strike,
                    years=year_fraction(src.calendar, run, held.expiry),
                    rate=src.rates.at(run),
                    dividend=check,
                )
                row["Current IV"] = iv
                if reason:
                    notes.append(reason)
    row["IV at Purchase"] = ivs.iv_at_purchase
    row["Target IV"] = ivs.target_iv
    if ivs.note:
        notes.insert(0, ivs.note)
    unique = list(dict.fromkeys(notes))
    row["IV Source"] = source
    row["Notes"] = "; ".join(unique) or None
    detail = {
        "id": pos.id,
        "contract": pos.contract_id,
        "entry": pos.entry_session.isoformat(),
        "quarter": pos.fiscal_quarter,
        "status": pos.status(run),
        "iv_source": source,
        "notes": unique,
    }
    return row, detail, released


def _failed_row(
    pos: PaperPositionRecord, error: str
) -> tuple[dict[str, Any], dict[str, Any], date | None]:
    row: dict[str, Any] = {c: None for c in TRACKER_COLUMNS}
    row.update({"Ticker": pos.security_id, "Purchase Price": pos.entry_price, "IV Source": None})
    row["Notes"] = PROVIDER_ERROR
    detail = {
        "id": pos.id,
        "contract": pos.contract_id,
        "entry": pos.entry_session.isoformat(),
        "quarter": pos.fiscal_quarter,
        "status": "open",
        "iv_source": None,
        "notes": [PROVIDER_ERROR],
        "error": _short(error),
    }
    return row, detail, None


def _workbook_row(row: dict[str, Any]) -> dict[str, Any]:
    out = dict(row)
    if out.get("Earnings Date"):
        out["Earnings Date"] = date.fromisoformat(out["Earnings Date"])
    return out


@register(
    "options.position.tracker",
    "The open paper positions on the run date, with the purchase price and IVs saved at "
    "record, and today's price and IV, in the owner's Position Tracker layout. Research only.",
    result=OptionsPositionTrackerTable,
    uses_providers=True,
    long_running=True,
    example="options position tracker --out ./options-scan-reports",
)
def position_tracker(p: OptionsPositionTrackerParams, ctx: Context) -> OptionsPositionTrackerTable:
    now = ctx.clock()
    run = p.as_of or last_closed_session(nyse_calendar(range(now.year - 1, now.year + 2)), now)
    path = None if p.out is None else p.out.expanduser() / workbook_name(run, WORKBOOK_TITLE)
    if path is not None:
        refuse_existing(path, p.overwrite)
    positions = [
        pos
        for pos in ctx.storage.paper_positions.list()
        if open_at(pos.entry_session, pos.state, pos.exit_session, run)
    ]
    built: list[tuple[dict[str, Any], dict[str, Any], date | None, date]] = []
    notes = [NOT_A_BROKER]
    if positions:
        src = _sources(ctx, run, DEFAULT_REGIME_START)
        progress = _progress(ctx)
        for index, pos in enumerate(positions):
            try:
                row, detail, released = _row(src, pos, run, now)
            except SobresError as exc:
                ctx.log.warning("options.name_skipped", ticker=pos.security_id, error=str(exc))
                row, detail, released = _failed_row(pos, str(exc))
            built.append((row, detail, released, pos.entry_session))
            progress((index + 1) / len(positions), f"priced {pos.security_id}")
        notes.append(
            f"current price is the contract's closing mid on {run.isoformat()}; IVs invert "
            "Black-Scholes at that close (Act/252, continuous rate "
            f"{src.rates.continuous:.2%}, {src.rates.source})"
        )
        computed = sum(1 for _, d, _, _ in built if d.get("iv_source") == "computed")
        if computed:
            notes.append(
                f"{computed} position(s) recorded before 0029: IV at Purchase and Target IV "
                "computed at the entry session, not saved"
            )
    else:
        notes.append(f"no open paper positions on {run.isoformat()}")
    built.sort(key=lambda b: tracker_sort_key(b[2], str(b[0]["Ticker"]), b[3]))
    rows = [b[0] for b in built]
    table = OptionsPositionTrackerTable(
        rows=rows,
        columns=[*TRACKER_COLUMNS, "IV Source", "Notes"],
        notes=notes,
        run_date=run.isoformat(),
        details=[b[1] for b in built],
        empty=not rows,
    )
    if path is not None:
        calendar = nyse_calendar(range(run.year - 1, run.year + 2))
        write_workbook(
            POSITION_TRACKER,
            [_workbook_row(r) for r in rows],
            path,
            stamp=utc_stamp(calendar.close_at(run)),
            overwrite=p.overwrite,
        )
        table.file = str(path)
    return table
