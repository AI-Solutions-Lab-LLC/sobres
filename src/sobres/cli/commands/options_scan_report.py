"""``sobres options scan-report``: the daily pre-earnings sheet (0028), an adapter only.

It fetches what one run date's report needs (the events whose reaction session is 11
sessions out, the universe, closes, ex-dividend dates, the bracket's close quotes, and each
name's prior events at the same session offsets), then hands it to
``sobres.core.options.scan_report``, which owns every rule and number. With ``--out`` it
writes ``<DIR>/<run date> - Options Scanner.xlsx`` from the owner's template (0029).

Research only. Nothing here sizes, scores, recommends or places an order.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, ClassVar

import pandas as pd
from pydantic import Field, model_validator

from sobres.cli.commands.options import (
    _REGIME,
    IndexName,
    OptionsTable,
    SectorParams,
    _admit,
    _progress,
    _short,
    _universe_config,
    sector_filter,
)
from sobres.cli.context import Context
from sobres.cli.excel import (
    OPTIONS_SCANNER,
    refuse_existing,
    utc_stamp,
    workbook_name,
    write_workbook,
)
from sobres.core.errors import (
    InsufficientDataError,
    ProviderError,
    SobresError,
    UsageError,
)
from sobres.core.options.calendar import (
    CALENDAR_VERSION,
    NEW_YORK,
    REPORT_OFFSET,
    SessionCalendar,
    last_closed_session,
    nyse_calendar,
    reaction_session,
    release_date,
    report_date,
)
from sobres.core.options.eligibility import event_as_of
from sobres.core.options.evaluation import DEFAULT_REGIME_START
from sobres.core.options.features import PriorEventIv, RampHistory, ramp_history
from sobres.core.options.models import (
    DividendSchedule,
    EarningsEventVersion,
    OptionContract,
    UniverseMember,
)
from sobres.core.options.pricing import continuous_rate, year_fraction
from sobres.core.options.scan_report import (
    GROUPS,
    TARGET_OFFSET,
    GroupQuote,
    PriorRamp,
    ReportRow,
    RowInputs,
    assemble_row,
    best_projected_return,
    bracket,
    buy,
    dividend_check,
    ex_date_between,
    excluded_by_reason,
    flat_columns,
    prior_iv,
    projected_return,
    provider_error_row,
    ramp_window,
    rank_key,
    sort_rows,
)
from sobres.core.options.strategy import ChainQuote, select_contract, select_expiry
from sobres.data.options.base import RequestBudget
from sobres.data.options.research import STRIKE_BAND, _nearest_strikes, group_versions
from sobres.registry import TickerList, register

RELEASE_WINDOW_FROM_DAYS = 9
RELEASE_WINDOW_TO_DAYS = 25
"""Calendar days after the run date read for releases: eleven sessions span 15 calendar
days in an ordinary stretch and up to 19 around holidays, so this has slack on both sides
and is then filtered exactly by report date (0028 design 1)."""
EXPIRY_LOOKAHEAD_DAYS = 45
"""Days past the release still listed: the 10-session expiry is always inside it."""
RATE_STALE_DAYS = 45
"""A risk-free observation older than this logs at WARNING (0028 SR11)."""
DIVIDEND_HISTORY_DAYS = 730
WORKBOOK_TITLE = "Options Scanner"
DISCLAIMER_NOTE = (
    "target price holds the spot at the run date's close and starts from the closing mid; "
    "the ramp is added in IV points to every strike"
)
RANK_NOTE = (
    "rows are ranked by projected return (Target Call Price / Call Price - 1 of the best "
    "call): the flat-spot scenario, not a probability of profit; unranked rows last"
)

_AS_OF = (
    "Run date: the session whose report is built. Default: the most recent NYSE session "
    "whose regular close has passed in New York, so a run before the close builds the "
    "previous session's report. Must be a session and not in the future."
)
_OUT = (
    "Directory to write '<run date> - Options Scanner.xlsx' into, filled from the owner's "
    "Options Scanner template. Default none: nothing is written, the result only goes to "
    "stdout. The directory is created if missing."
)
_OVERWRITE = (
    "Replace the run date's file if it exists. Default off: an existing file is never "
    "replaced, and the run stops with exit 2. Requires --out."
)
_RISK_FREE = (
    "Annual simple risk-free rate to use instead of the proxy. Default none: FRED DTB3 with "
    "a FRED key, else Ken French RF (keyless), the latest observation on or before the run "
    "date. Converted once to continuous compounding as ln(1 + y)."
)
_TICKERS = "Restrict to these tickers. Default: every name the index and universe admit."
_REPORT_INDEX = (
    "Index whose constituents the universe starts from. Default nyse-nasdaq: every common "
    "stock with a primary NYSE or NASDAQ listing, from a dated snapshot bundled with sobres "
    "(0031). nasdaq100 and sp500: those lists. all: every name on the earnings calendar. "
    "Ignored when --tickers is given."
)


def _cap_band(p: OptionsScanReportParams) -> dict[str, float | None] | None:
    """The market-cap band in effect, or None when no band applies (0031 MX2)."""
    cap_max = None if p.no_cap_ceiling else p.cap_max
    if p.cap_min is None and cap_max is None:
        return None
    return {"cap_min": p.cap_min, "cap_max": cap_max}


class OptionsScanReportParams(SectorParams):
    index: IndexName = Field(default="nyse-nasdaq", description=_REPORT_INDEX)
    as_of: date | None = Field(default=None, description=_AS_OF)
    tickers: TickerList | None = Field(default=None, description=_TICKERS)
    cap_min: float | None = Field(
        default=None,
        gt=0,
        description=(
            "Smallest market cap admitted, in USD. Default none: every market cap (0031); the "
            "$0.05 spread gate, not size, decides liquidity."
        ),
    )
    cap_max: float | None = Field(
        default=None,
        gt=0,
        description="Largest market cap admitted, in USD. Default none: no ceiling (0031).",
    )
    no_cap_ceiling: bool = Field(
        default=False,
        description="Ignore --cap-max. Default off; with no --cap-max there is no ceiling anyway.",
    )
    all_sectors: bool = Field(
        default=False,
        description=(
            "Deprecated (0030): every GICS sector is admitted by default, so this flag "
            "changes nothing and logs a warning. Use --sectors to filter."
        ),
    )
    regime_start: date = Field(default=DEFAULT_REGIME_START, description=_REGIME)
    risk_free: float | None = Field(default=None, description=_RISK_FREE)
    out: Path | None = Field(default=None, description=_OUT)
    overwrite: bool = Field(default=False, description=_OVERWRITE)

    @model_validator(mode="after")
    def _report_rules(self) -> OptionsScanReportParams:
        if self.overwrite and self.out is None:
            raise ValueError("--overwrite requires --out")
        if (
            not self.no_cap_ceiling
            and self.cap_min is not None
            and self.cap_max is not None
            and self.cap_max < self.cap_min
        ):
            raise ValueError("--cap-max must not be below --cap-min")
        if self.as_of is not None:
            calendar = nyse_calendar(range(self.as_of.year - 1, self.as_of.year + 2))
            if not calendar.is_session(self.as_of):
                raise ValueError(f"--as-of {self.as_of} is not an NYSE session; pass a trading day")
            if self.as_of > datetime.now(NEW_YORK).date():
                raise ValueError(f"--as-of {self.as_of} is in the future")
        return self


class OptionsScanReportTable(OptionsTable):
    column_kinds: ClassVar[dict[str, str]] = {
        **{c: "text" for c in flat_columns()},
        "Market Cap": "int",
        "Last Closing Price": "price",
        **{f"{g} Call Price": "price" for g in GROUPS},
        **{f"{g} Target Call Price": "price" for g in GROUPS},
        **{f"{g} Call IV": "value" for g in GROUPS},
        **{f"{g} Target IV": "value" for g in GROUPS},
    }
    run_date: str
    target_date: str
    reaction_session: str
    entry_session: str = ""
    """The session whose close buys the report's calls: the run date (0031 D13, MXR1)."""
    releases: list[str] = Field(default_factory=list)
    rate: dict[str, Any] = Field(default_factory=dict)
    coverage: dict[str, Any] = Field(default_factory=dict)
    details: list[dict[str, Any]] = Field(default_factory=list)
    file: str | None = None
    empty: bool = False

    def header_lines(self) -> list[str]:
        r = self.rate
        released = " and ".join(self.releases) if self.releases else "none"
        lines = [
            f"scan report {self.run_date}: releases {released} "
            f"(reaction session {self.reaction_session}; buy at the {self.entry_session} close)",
            f"target date {self.target_date} close; rate {r.get('continuous', 0):.2%} cont. "
            f"({r.get('source', '')}, {r.get('observed', '')}); Act/252",
        ]
        excluded = sum(1 for row in self.rows if row.get("Exclude Reason"))
        if self.file is not None:
            lines.append(f"wrote {self.file} ({len(self.rows)} rows, {excluded} excluded)")
        if self.empty:
            lines.append(
                f"report empty: no universe event has its reaction session on "
                f"{self.reaction_session}"
            )
        c = self.coverage
        if c:
            parts = [f"rows {c.get('rows', 0)}"]
            for reason, n in (c.get("excluded_by_reason") or {}).items():
                parts.append(f"{reason} {n}")
            for key in ("skipped_unconfirmed", "skipped_session_unknown"):
                if c.get(key):
                    parts.append(f"{key} {c[key]}")
            for reason, n in sorted((c.get("universe_excluded") or {}).items()):
                parts.append(f"universe {reason} {n}")
            lines.append("coverage: " + ", ".join(parts))
        return [*lines, *super().header_lines()]

    def render_rich(self, console: Any) -> None:
        """One block per company: the five base columns, then each group on its own line."""

        def cell(column: str, value: Any) -> str:
            if value is None:
                return "-"
            if column.endswith("IV"):
                return f"{value:.4f}"
            if column.endswith("Price"):
                return f"{value:,.2f}"
            if column == "Market Cap":
                return f"{value:,}"
            return str(value)

        for row in self.rows:
            head = "  ".join(f"{c}: {cell(c, row.get(c))}" for c in flat_columns()[:5])
            console.print(head, markup=False, soft_wrap=True)
            for g in GROUPS:
                parts = [
                    f"{f.replace('Call ', '')} {cell(f'{g} {f}', row.get(f'{g} {f}'))}"
                    for f in ("Call Description", "Call Price", "Call IV", "Target IV",
                              "Target Call Price")
                ]  # fmt: skip
                console.print(f"  {g:<13}" + "  ".join(parts), markup=False, soft_wrap=True)
            console.print(
                f"  Exclude Reason: {row.get('Exclude Reason') or '-'}",
                markup=False,
                soft_wrap=True,
            )
        if not self.rows:
            console.print("no rows", markup=False)


@dataclass(frozen=True)
class RateBlock:
    source: str
    observed: date
    annual: float
    continuous: float
    series: pd.Series = field(repr=False, compare=False)

    def at(self, day: date) -> float:
        """The continuous rate from the latest observation on or before ``day``."""
        if self.series.empty:
            return self.continuous
        upto = self.series.loc[: pd.Timestamp(day)]
        return continuous_rate(float(upto.iloc[-1])) if not upto.empty else self.continuous

    def payload(self) -> dict[str, Any]:
        return {
            "source": self.source,
            "observed": self.observed.isoformat(),
            "annual": round(self.annual, 8),
            "continuous": round(self.continuous, 8),
            "convention": "continuous = ln(1 + annual)",
        }


def _rate_block(risk_free: float | None, run: date, start: date, ctx: Context) -> RateBlock:
    """0015's proxy on or before the run date, or exit 5 (0028 SR11)."""
    from sobres.cli.commands.optimize import resolve_risk_free

    hint = (
        "pass --risk-free <annual decimal>, or set a FRED key (sobres config set "
        "fred_api_key <KEY>) so FRED DTB3 is used"
    )
    if risk_free is not None:
        y = float(risk_free)
        return RateBlock("given --risk-free", run, y, continuous_rate(y), pd.Series(dtype=float))
    try:
        _, source, series = resolve_risk_free(None, start, run, "USD", ctx)
    except (ProviderError, InsufficientDataError) as exc:
        raise InsufficientDataError(f"no risk-free rate: {exc.message}", hint=hint) from exc
    series = series.dropna().sort_index()
    upto = series.loc[: pd.Timestamp(run)]
    if upto.empty:
        raise InsufficientDataError(f"no risk-free observation on or before {run}", hint=hint)
    observed = pd.Timestamp(upto.index[-1]).date()
    annual = float(upto.iloc[-1])
    if (run - observed).days > RATE_STALE_DAYS:
        ctx.log.warning(
            "scan_report.rate_stale",
            observed=observed.isoformat(),
            run_date=run.isoformat(),
            days=(run - observed).days,
            detail="the latest risk-free observation is more than 45 days old",
        )
    name = next((n for n in ("FRED DTB3", "Ken French RF") if source.startswith(n)), source)
    return RateBlock(name, observed, annual, continuous_rate(annual), upto)


# --------------------------------------------------------------------------- #
# Fetching
# --------------------------------------------------------------------------- #


def _standard_calls(contracts: Sequence[OptionContract]) -> list[OptionContract]:
    """Standard 100-share USD calls (0028 design 2)."""
    return [
        c
        for c in contracts
        if c.right == "C"
        and (c.multiplier or 0) == 100
        and c.currency == "USD"
        and c.deliverable == "100 shares"
    ]


def _listed_calls(
    options: Any, ticker: str, session: date, release: date, spot: float
) -> list[OptionContract]:
    return _standard_calls(
        options.contracts(
            ticker,
            session,
            expiry_from=release + timedelta(days=1),
            expiry_to=release + timedelta(days=EXPIRY_LOOKAHEAD_DAYS),
            strike_min=spot * (1 - STRIKE_BAND),
            strike_max=spot * (1 + STRIKE_BAND),
        )
    )


def _quotes(
    options: Any, contracts: Sequence[OptionContract], session: date, budget: RequestBudget
) -> dict[str, Any]:
    if not contracts:
        return {}
    batch = options.eod_quotes(sorted({c.vendor_id for c in contracts}), session, budget)
    if batch.checkpoint is not None:
        raise ProviderError(batch.checkpoint.reason, provider=str(getattr(options, "name", "")))
    return {o.quote.contract_id: o.quote for o in batch.observations}


def _mid(quote: Any) -> float | None:
    if quote is None or quote.bid <= 0 or quote.ask < quote.bid:
        return None
    return float((quote.bid + quote.ask) / 2.0)


@dataclass
class NameData:
    closes: dict[date, float]
    schedule: DividendSchedule | None
    priors: list[PriorRamp]
    ramp: RampHistory
    requests: int = 0


def _prior_ramp(
    ticker: str,
    event: EarningsEventVersion,
    calendar: SessionCalendar,
    closes: dict[date, float],
    schedule: DividendSchedule | None,
    rates: RateBlock,
    options: Any,
    budget: RequestBudget,
) -> PriorRamp:
    """One prior event's IV at 11 and 1 sessions before its reaction (0028 design 5)."""
    released = release_date(event)
    reaction = reaction_session(calendar, event)
    entry, target = ramp_window(calendar, reaction)

    def missing(note: str, contract: str | None = None) -> PriorRamp:
        return PriorRamp(released, event.session, entry, target, contract, None, None, None, note)

    s_entry, s_target = closes.get(entry), closes.get(target)
    if s_entry is None or s_target is None:
        return missing("no underlying close at the entry or target session")
    listed = _listed_calls(options, ticker, entry, released, s_entry)
    expiry = select_expiry({c.expiry for c in listed}, released, "after_10bd", calendar)
    if expiry is None:
        return missing("no listed expiry 10 or more sessions after the release")
    near = _nearest_strikes([c for c in listed if c.expiry == expiry], s_entry)
    at_entry = _quotes(options, near, entry, budget)
    chain = [ChainQuote(c, at_entry[c.vendor_id]) for c in near if c.vendor_id in at_entry]
    sel = select_contract(chain, s_entry, released, "after_10bd", calendar)
    if sel.contract is None or sel.quote is None:
        return missing("no quote on the selected expiry at the entry session")
    dividend = ex_date_between(schedule, entry, expiry)
    if dividend is not False and sel.quote.iv is None:
        # the vendor IV is the only source with a dividend in the window, and it has none
        return missing("dividend in window and no vendor IV", sel.contract.vendor_id)
    q_target = _quotes(options, [sel.contract], target, budget).get(sel.contract.vendor_id)
    if q_target is None:
        return missing("no quote at the target session", sel.contract.vendor_id)
    k = sel.contract.strike
    iv_entry, source = prior_iv(
        mid=_mid(sel.quote),
        spot=s_entry,
        strike=k,
        years=year_fraction(calendar, entry, expiry),
        rate=rates.at(entry),
        dividend_in_window=dividend,
        vendor_iv=sel.quote.iv,
    )
    iv_target, _ = prior_iv(
        mid=_mid(q_target),
        spot=s_target,
        strike=k,
        years=year_fraction(calendar, target, expiry),
        rate=rates.at(target),
        dividend_in_window=dividend,
        vendor_iv=q_target.iv,
    )
    return PriorRamp(
        released,
        event.session,
        entry,
        target,
        sel.contract.vendor_id,
        iv_entry,
        iv_target,
        source,
        None if iv_entry is not None and iv_target is not None else "IV unavailable",
    )


def _history(
    ticker: str,
    priors: Sequence[EarningsEventVersion],
    run: date,
    regime_start: date,
    calendar: SessionCalendar,
    closes: dict[date, float],
    schedule: DividendSchedule | None,
    rates: RateBlock,
    options: Any,
    budget: RequestBudget,
) -> tuple[list[PriorRamp], RampHistory]:
    """Walk prior events newest first until three have both IVs (0018 ramp_history)."""
    measured: list[PriorRamp] = []
    for event in sorted(priors, key=lambda e: release_date(e), reverse=True):
        if sum(1 for m in measured if m.ramp is not None) >= 3:
            break
        if release_date(event) < regime_start:
            break
        measured.append(
            _prior_ramp(ticker, event, calendar, closes, schedule, rates, options, budget)
        )
    history = ramp_history(
        [PriorEventIv(m.release, m.iv_entry, m.iv_target) for m in measured],
        regime_start=regime_start,
        cutoff=run,
    )
    return sorted(measured, key=lambda m: m.release), history


def _row_for(
    member: UniverseMember,
    event: EarningsEventVersion,
    priors: Sequence[EarningsEventVersion],
    run: date,
    target: date,
    p: OptionsScanReportParams,
    calendar: SessionCalendar,
    rates: RateBlock,
    ctx: Context,
    options: Any,
    dividends: Any,
    budget: RequestBudget,
) -> tuple[ReportRow, dict[str, Any]]:
    ticker = event.security_id
    released = release_date(event)
    closes = dict(ctx.underlying_closes(ticker, p.regime_start - timedelta(days=30), run))
    close = closes.get(run)
    if close is None:
        raise ProviderError(f"no {ticker} close on {run}", provider="prices")
    try:
        schedule: DividendSchedule | None = dividends.ex_dividends(
            ticker, run - timedelta(days=DIVIDEND_HISTORY_DAYS), run
        )
    except ProviderError as exc:
        ctx.log.warning("scan_report.dividends_unavailable", ticker=ticker, error=str(exc))
        schedule = None
    measured, history = _history(
        ticker, priors, run, p.regime_start, calendar, closes, schedule, rates, options, budget
    )
    expiry = None
    found_bracket = None
    group_quotes: dict[str, GroupQuote] = {}
    check = dividend_check(schedule, run, run)
    if history.status == "ok":
        listed = _listed_calls(options, ticker, run, released, close)
        expiry = select_expiry({c.expiry for c in listed}, released, "after_10bd", calendar)
        if expiry is not None:
            check = dividend_check(schedule, run, expiry)
            on_expiry = [c for c in listed if c.expiry == expiry]
            found_bracket = bracket((c.strike for c in on_expiry), close)
            if check.reason is None:
                by_group = {
                    g: c
                    for g in GROUPS
                    if (k := found_bracket.strike(g)) is not None
                    for c in on_expiry
                    if c.strike == k
                }
                quoted = _quotes(options, list(by_group.values()), run, budget)
                for g, c in by_group.items():
                    q = quoted.get(c.vendor_id)
                    group_quotes[g] = GroupQuote(
                        c.vendor_id,
                        c.strike,
                        None if q is None else float(q.bid),
                        None if q is None else float(q.ask),
                        None if q is None else q.iv,
                    )
    row = assemble_row(
        RowInputs(
            ticker=ticker,
            market_cap=member.market_cap,
            close=close,
            release=released,
            session=event.session,
            run_date=run,
            target_date=target,
            years_now=0.0 if expiry is None else year_fraction(calendar, run, expiry),
            years_target=0.0 if expiry is None else year_fraction(calendar, target, expiry),
            rate=rates.continuous,
            ramp=history,
            dividend=check,
            expiry=expiry,
            bracket=found_bracket,
            quotes=group_quotes,
        )
    )
    return row, _detail(row, member, check, measured, history)


def _detail(
    row: ReportRow,
    member: UniverseMember,
    check: Any,
    measured: Sequence[PriorRamp],
    history: RampHistory,
) -> dict[str, Any]:
    return {
        "ticker": row.ticker,
        "company": None,
        "industry": None,
        "sector": member.sector,
        "expiry": None if row.expiry is None else row.expiry.isoformat(),
        "dividend_basis": check.basis,
        "projected_ex_date": None if check.projected is None else check.projected.isoformat(),
        "best_projected_return": best_projected_return(row),
        "buy": buy(row),
        "groups": {
            g.group: {
                "projected_return": projected_return(g),
                "strike": g.strike,
                "contract_id": g.contract_id,
                "bid": g.bid,
                "ask": g.ask,
                "vendor_iv": g.vendor_iv,
            }
            for g in row.groups
        },
        "ramp": {
            "status": history.status,
            "events": [
                {
                    "release": m.release.isoformat(),
                    "session": m.session,
                    "entry": m.entry.isoformat(),
                    "target": m.target.isoformat(),
                    "contract_id": m.contract_id,
                    "iv_entry": m.iv_entry,
                    "iv_target": m.iv_target,
                    "ramp": m.ramp,
                    "iv_source": m.source,
                    "note": m.note,
                }
                for m in measured
            ],
            "ramps": list(history.ramps),
            "median": history.median_ramp,
        },
    }


# --------------------------------------------------------------------------- #
# The command
# --------------------------------------------------------------------------- #


def _close_or_none(ctx: Context, ticker: str, run: date) -> float | None:
    try:
        found = dict(ctx.underlying_closes(ticker, run, run))
    except SobresError:
        return None
    return found.get(run)


def _report_path(out: Path, run: date) -> Path:
    return out.expanduser() / workbook_name(run, WORKBOOK_TITLE)


def _workbook_row(values: dict[str, Any]) -> dict[str, Any]:
    """The flat row with the earnings date as a date, so the cell is an Excel date (XL4)."""
    return {**values, "Earnings Date": date.fromisoformat(values["Earnings Date"])}


@register(
    "options.scan_report",
    "The daily pre-earnings sheet: every universe company 11 sessions before its reaction "
    "session, with the bracketing calls priced at today's close and projected to the last "
    "close before the print, and the max in-the-money call to buy at that close if both "
    "calls quote within $0.05 and it projects a profit. Research only.",
    result=OptionsScanReportTable,
    long_running=True,
    example="options scan-report --as-of 2026-10-07 --out ./options-scan-reports",
)
def scan_report(p: OptionsScanReportParams, ctx: Context) -> OptionsScanReportTable:
    now = ctx.clock()
    run = p.as_of or last_closed_session(nyse_calendar(range(now.year - 1, now.year + 2)), now)
    calendar = nyse_calendar(range(min(p.regime_start.year, run.year) - 1, run.year + 2))
    if p.regime_start > run:
        raise UsageError(f"--regime-start {p.regime_start} is after the run date {run}")
    reaction = calendar.session_after(run, REPORT_OFFSET)
    target = calendar.session_before(reaction, TARGET_OFFSET)
    entry = run  # the report is for that day's purchases, at its close (0031 D13)
    path = None if p.out is None else _report_path(p.out, run)
    if path is not None:
        refuse_existing(path, p.overwrite)
    rates = _rate_block(p.risk_free, run, p.regime_start, ctx)

    earnings = ctx.earnings_source()
    members_of = None if p.tickers is not None else ctx.index_members(p.index)
    wanted = (
        sorted(set(p.tickers))
        if p.tickers is not None
        else (None if members_of is None else sorted(members_of.tickers))
    )
    window = (
        run + timedelta(days=RELEASE_WINDOW_FROM_DAYS),
        run + timedelta(days=RELEASE_WINDOW_TO_DAYS),
    )
    fetched = earnings.events(window[0], window[1], tickers=wanted)
    if members_of is not None:
        fetched = [v for v in fetched if members_of.contains(v.security_id)]
    close = calendar.close_at(run)
    cutoff = max(close, now)  # release dates as known now, never before R's close (SR27)
    skipped: Counter[str] = Counter()
    skipped_names: dict[str, str] = {}
    after_close: list[str] = []
    candidates: list[EarningsEventVersion] = []
    for versions in group_versions(fetched).values():
        known = event_as_of(versions, cutoff)
        if known is None or report_date(calendar, known) != run:
            continue
        if known.status != "confirmed":
            skipped["skipped_unconfirmed"] += 1
            skipped_names[known.security_id] = f"skipped_unconfirmed ({known.status})"
        elif known.time_uncertain:
            skipped["skipped_session_unknown"] += 1
            skipped_names[known.security_id] = "skipped_session_unknown"
        else:
            candidates.append(known)
            if known.available_at > close:
                after_close.append(known.security_id)

    notes: list[str] = [
        DISCLAIMER_NOTE,
        RANK_NOTE,
        "release dates are as known when the report was built, not at the run date's close: "
        "the calendar keeps only each event's latest version",
    ]
    if members_of is not None:
        notes.append(members_of.note())
    elif p.tickers is not None and p.index != "all":
        notes.append(f"--tickers given; --index not applied (would have been {p.index})")
    if p.all_sectors:
        ctx.log.warning(
            "options.deprecated_flag",
            flag="--all-sectors",
            note="every sector is admitted by default (0030); use --sectors to filter",
        )
    universe = _universe_config(
        sector_filter(p, ctx),
        p.regime_start,
        p.market,
        p.cap_min,
        None if p.no_cap_ceiling else p.cap_max,
    )
    names = sorted({e.security_id for e in candidates})
    included: dict[str, UniverseMember] = {}
    universe_excluded: dict[str, str] = {}
    if names:
        admitted = _admit(ctx, names, run, universe)
        included, universe_excluded = admitted.included, admitted.excluded
        if admitted.resolved.flags:
            notes.append("universe inputs flagged: " + ", ".join(sorted(admitted.resolved.flags)))
    events = [e for e in candidates if e.security_id in included]

    pairs: list[tuple[ReportRow, dict[str, Any]]] = []
    failed: dict[str, str] = {}
    if events:
        admitted_names = sorted({e.security_id for e in events})
        history = earnings.events(p.regime_start, run, tickers=admitted_names)
        prior_by_name: dict[str, list[EarningsEventVersion]] = {}
        for versions in group_versions(history).values():
            known = event_as_of(versions, cutoff)
            if (
                known is None
                or known.status != "confirmed"
                or known.time_uncertain
                or reaction_session(calendar, known) > run
            ):
                continue
            prior_by_name.setdefault(known.security_id, []).append(known)
        options = ctx.options_source()
        dividends = ctx.dividend_source()
        budget = ctx.request_budget()
        progress = _progress(ctx)
        ordered_events = sorted(events, key=lambda e: (release_date(e), e.security_id))
        for index, event in enumerate(ordered_events):
            ticker = event.security_id
            try:
                pair = _row_for(
                    included[ticker],
                    event,
                    prior_by_name.get(ticker, []),
                    run,
                    target,
                    p,
                    calendar,
                    rates,
                    ctx,
                    options,
                    dividends,
                    budget,
                )
            except (ProviderError, InsufficientDataError) as exc:
                failed[ticker] = str(exc)
                ctx.log.warning(
                    "options.name_skipped", ticker=ticker, reason="provider_error", error=str(exc)
                )
                pair = (
                    provider_error_row(
                        ticker,
                        included[ticker].market_cap,
                        _close_or_none(ctx, ticker, run),
                        release_date(event),
                        event.session,
                    ),
                    {"ticker": ticker, "error": _short(str(exc)), "buy": None},
                )
            pairs.append(pair)
            progress((index + 1) / len(events), f"priced {ticker}")
        if len(failed) == len(events):
            raise ProviderError(
                f"every admitted name failed at the provider ({len(failed)}): "
                + "; ".join(f"{t}: {_short(e, 80)}" for t, e in sorted(failed.items())),
                provider=str(getattr(options, "name", "options")),
                hint="wait and retry, or narrow with --index or --tickers",
            )
    if coverage_after := sorted(n for n in after_close if n in included):
        notes.append(
            "published or revised after the run date's close: " + ", ".join(coverage_after)
        )
    if failed:
        notes.append(
            f"{len(failed)} name(s) marked Provider Error after provider failures: "
            + ", ".join(sorted(failed))
            + "; the rest of the report is complete"
        )
    pairs.sort(key=lambda pair: rank_key(pair[0]))
    ordered = sort_rows(r for r, _ in pairs)
    details = [d for _, d in pairs]
    values = [r.values() for r in ordered]
    releases = sorted(
        {f"{'BO' if r.session == 'BMO' else 'AC'} {r.release.isoformat()}" for r in ordered},
        key=lambda s: (s[3:], s[:2]),
    )
    coverage: dict[str, Any] = {
        "rows": len(ordered),
        "excluded_rows": sum(1 for r in ordered if r.excluded),
        "excluded_by_reason": excluded_by_reason(ordered),
        "skipped_unconfirmed": skipped.get("skipped_unconfirmed", 0),
        "skipped_session_unknown": skipped.get("skipped_session_unknown", 0),
        "skipped_names": dict(sorted(skipped_names.items())),
        "revised_after_close": sorted(n for n in after_close if n in included),
        "universe_excluded": dict(Counter(universe_excluded.values())),
        "universe_excluded_names": dict(sorted(universe_excluded.items())),
    }
    parameters: dict[str, Any] = {
        "run_date": run.isoformat(),
        "target_date": target.isoformat(),
        "reaction_session": reaction.isoformat(),
        "entry_session": entry.isoformat(),
        "release_window": [window[0].isoformat(), window[1].isoformat()],
        "diversifier_sector": p.diversifier_sector,
        "market": p.market,
        "index": p.index,
        "cap_band": _cap_band(p),
        "regime_start": p.regime_start.isoformat(),
        "sectors": p.sectors,
        "calendar_version": CALENDAR_VERSION,
        "expiry_rule": "after_10bd",
        "day_count": "Act/252",
    }
    table = OptionsScanReportTable(
        rows=values,
        columns=flat_columns(),
        parameters=parameters,
        notes=notes,
        run_date=run.isoformat(),
        target_date=target.isoformat(),
        reaction_session=reaction.isoformat(),
        entry_session=entry.isoformat(),
        releases=releases,
        rate=rates.payload(),
        coverage=coverage,
        details=details,
        empty=not ordered,
    )
    if path is not None:
        write_workbook(
            OPTIONS_SCANNER,
            [_workbook_row(v) for v in values],
            path,
            stamp=utc_stamp(calendar.close_at(run)),
            overwrite=p.overwrite,
        )
        table.file = str(path)
    return table
