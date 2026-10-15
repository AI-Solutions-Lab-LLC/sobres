"""``sobres options liquid-universe``: today's names whose calls near the money quote within
$0.05 (0031 design 9, D9).

For each name of the index (default ``nyse-nasdaq``): the last close, the reference expiry (the
earliest standard monthly 10 or more sessions out, A7), the Largest ITM and Smallest OTM calls
on it, and the $0.05 gate on their last closing NBBO. The passing tickers go to
``<out>/<date>.json``, which ``backtest run max-itm-call-v1 --universe-file`` reads.

It reads about three requests per name under the options request budget (0025), records a
checkpoint every 100 names and whenever the budget runs out, and a rerun of the same date
resumes from it without reading a finished name again.
"""

from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path
from typing import Any, ClassVar

from pydantic import Field

from sobres.cli.commands.options import IndexName, OptionsTable
from sobres.cli.context import Context
from sobres.core.errors import ProviderError, SobresError, UsageError
from sobres.core.options.calendar import (
    SessionCalendar,
    last_closed_session,
    nyse_calendar,
)
from sobres.core.options.max_itm import (
    GATED_GROUPS,
    REFERENCE_MIN_SESSIONS,
    failed_groups,
    reference_expiry,
)
from sobres.core.options.scan_report import bracket
from sobres.registry import Params, TickerList, register

CHECKPOINT_EVERY = 100
EXPIRY_WINDOW_DAYS = 75
"""Calendar days of expiries listed: two monthly cycles past the 10-session floor."""
STRIKE_BAND = 0.20
"""Strikes within 20% of the close are listed: the bracket is always inside it."""
EXPIRY_RULE = (
    f"earliest standard monthly expiry at least {REFERENCE_MIN_SESSIONS} sessions after the "
    "scan date (0031 A7)"
)
COLUMNS = [
    "ticker", "status", "close", "expiry", "itm_strike", "itm_bid", "itm_ask", "otm_strike",
    "otm_bid", "otm_ask",
]  # fmt: skip

_OUT = "Directory for <date>.json and its checkpoint. Required."
_AS_OF = "Scan date. Default: the last closed NYSE session."
_INDEX = "Index scanned. Default nyse-nasdaq: every NYSE and NASDAQ common stock (0031)."
_TICKERS = "Scan only these tickers. Default: every member of the index."
_OVERWRITE = "Replace an existing <date>.json. Default off: a finished day is never replaced."


class OptionsLiquidUniverseParams(Params):
    out: Path = Field(description=_OUT)
    as_of: date | None = Field(default=None, description=_AS_OF)
    index: IndexName = Field(default="nyse-nasdaq", description=_INDEX)
    tickers: TickerList | None = Field(default=None, description=_TICKERS)
    overwrite: bool = Field(default=False, description=_OVERWRITE)


class OptionsLiquidUniverseTable(OptionsTable):
    column_kinds: ClassVar[dict[str, str]] = {
        "ticker": "text",
        "status": "text",
        "close": "price",
        "expiry": "text",
        "itm_strike": "price",
        "itm_bid": "price",
        "itm_ask": "price",
        "otm_strike": "price",
        "otm_bid": "price",
        "otm_ask": "price",
    }
    file: str | None = None
    passing: int = 0

    def header_lines(self) -> list[str]:
        lines = [f"liquid universe: {self.passing} of {len(self.rows)} names pass"]
        if self.file:
            lines.append(f"wrote {self.file}")
        return [*lines, *super().header_lines()]


def _checkpoint(out: Path, run: date) -> Path:
    return out / f"{run.isoformat()}.checkpoint.json"


def _scan_one(
    ctx: Context,
    options: Any,
    calendar: SessionCalendar,
    ticker: str,
    run: date,
    budget: Any,
) -> dict[str, Any]:
    """One name's row; ``status`` is ``pass`` or the reason it failed."""
    row: dict[str, Any] = {c: None for c in COLUMNS}
    row["ticker"] = ticker
    closes = dict(ctx.underlying_closes(ticker, run - timedelta(days=10), run))
    close = closes.get(run)
    if close is None:
        row["status"] = "no_close"
        return row
    row["close"] = close
    listed = [
        c
        for c in options.contracts(
            ticker,
            run,
            expiry_from=run + timedelta(days=1),
            expiry_to=run + timedelta(days=EXPIRY_WINDOW_DAYS),
            strike_min=close * (1 - STRIKE_BAND),
            strike_max=close * (1 + STRIKE_BAND),
        )
        if c.right == "C"
    ]
    expiry = reference_expiry((c.expiry for c in listed), run, calendar)
    if expiry is None:
        row["status"] = "no_expiry"
        return row
    row["expiry"] = expiry.isoformat()
    on_expiry = [c for c in listed if c.expiry == expiry]
    found = bracket((c.strike for c in on_expiry), close)
    picked = {
        "Largest ITM": next((c for c in on_expiry if c.strike == found.largest_itm), None),
        "Smallest OTM": next((c for c in on_expiry if c.strike == found.smallest_otm), None),
    }
    row["itm_strike"], row["otm_strike"] = found.largest_itm, found.smallest_otm
    if any(c is None for c in picked.values()):
        row["status"] = "no_strike"
        return row
    ids = {c.vendor_id: g for g, c in picked.items() if c is not None}
    batch = options.eod_quotes(sorted(ids), run, budget)
    if batch.checkpoint is not None:
        raise _BudgetOutError(batch.checkpoint.reason)
    quotes: dict[str, tuple[float | None, float | None] | None] = dict.fromkeys(GATED_GROUPS)
    for o in batch.observations:
        quotes[ids[o.quote.contract_id]] = (o.quote.bid, o.quote.ask)
    for group, prefix in (("Largest ITM", "itm"), ("Smallest OTM", "otm")):
        q = quotes.get(group)
        if q is not None:
            row[f"{prefix}_bid"], row[f"{prefix}_ask"] = q
    if any(quotes.get(g) is None for g in GATED_GROUPS):
        row["status"] = "no_quote"
    elif failed_groups(quotes):
        row["status"] = "spread_wide"
    else:
        row["status"] = "pass"
    return row


class _BudgetOutError(Exception):
    """The request budget ran out mid-scan; the checkpoint keeps what was finished."""


@register(
    "options.liquid_universe",
    "Today's names whose Largest ITM and Smallest OTM calls on the reference monthly expiry "
    "quote within $0.05: the backtest universe of the max in-the-money call. Research only.",
    result=OptionsLiquidUniverseTable,
    uses_providers=True,
    long_running=True,
    example="options liquid-universe --out ./liquid-universe",
)
def liquid_universe(p: OptionsLiquidUniverseParams, ctx: Context) -> OptionsLiquidUniverseTable:
    now = ctx.clock()
    calendar = nyse_calendar(range(now.year - 2, now.year + 2))
    run = p.as_of or last_closed_session(calendar, now)
    if not calendar.is_session(run):
        raise UsageError(f"--as-of {run} is not an NYSE session; pass a trading day")
    out = p.out.expanduser()
    final = out / f"{run.isoformat()}.json"
    if final.exists() and not p.overwrite:
        raise UsageError(f"{final} exists", hint="pass --overwrite to replace it")
    members = None if p.tickers is not None else ctx.index_members(p.index)
    names = (
        sorted(set(p.tickers))
        if p.tickers is not None
        else sorted(members.tickers)
        if members is not None
        else []
    )
    if not names:
        raise UsageError("--index all has no member list: pass --tickers or an index")
    out.mkdir(parents=True, exist_ok=True)
    cp_path = _checkpoint(out, run)
    done: dict[str, dict[str, Any]] = {}
    if cp_path.exists() and not p.overwrite:
        saved = json.loads(cp_path.read_text(encoding="utf-8"))
        if saved.get("index") == p.index:
            done = {r["ticker"]: r for r in saved.get("rows", [])}
    options = ctx.options_source()
    budget = ctx.request_budget()

    def save_checkpoint() -> None:
        doc = {"date": run.isoformat(), "index": p.index, "rows": list(done.values())}
        cp_path.write_text(json.dumps(doc, indent=1, sort_keys=True) + "\n", encoding="utf-8")

    todo = [n for n in names if n not in done]
    for i, ticker in enumerate(todo):
        try:
            done[ticker] = _scan_one(ctx, options, calendar, ticker, run, budget)
        except _BudgetOutError as exc:
            save_checkpoint()
            raise ProviderError(
                f"options request budget ran out after {len(done)} of {len(names)} names ({exc})",
                provider=str(getattr(options, "name", "options")),
                hint=f"run the same command again: it resumes from {cp_path}",
            ) from None
        except SobresError as exc:
            ctx.log.warning("liquid_universe.name_failed", ticker=ticker, error=str(exc)[:200])
            done[ticker] = {**dict.fromkeys(COLUMNS), "ticker": ticker, "status": "provider_error"}
        if (i + 1) % CHECKPOINT_EVERY == 0:
            save_checkpoint()
        ctx.report_progress((i + 1) / max(1, len(todo)), f"scanned {ticker}")
    rows = [done[n] for n in names]
    passing = [r["ticker"] for r in rows if r["status"] == "pass"]
    failures: dict[str, int] = {}
    for r in rows:
        if r["status"] != "pass":
            failures[r["status"]] = failures.get(r["status"], 0) + 1
    doc = {
        "date": run.isoformat(),
        "index": p.index if p.tickers is None else "tickers",
        "index_as_of": None if members is None else members.as_of.isoformat(),
        "expiry_rule": EXPIRY_RULE,
        "gate": "Largest ITM and Smallest OTM each quote round(100*ask) - round(100*bid) <= 5",
        "tickers": passing,
        "failures": dict(sorted(failures.items())),
        "failed": {r["ticker"]: r["status"] for r in rows if r["status"] != "pass"},
    }
    final.write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8")
    cp_path.unlink(missing_ok=True)
    notes = [
        "membership by today's spreads: names liquid in the past but not now are left out, so "
        "a backtest on this file may look better than live trading (0031 MX13)",
        f"reference expiry: {EXPIRY_RULE}",
    ]
    if members is not None:
        notes.append(members.note())
    return OptionsLiquidUniverseTable(
        rows=rows,
        columns=COLUMNS,
        parameters={"date": run.isoformat(), "index": doc["index"], "file": str(final)},
        notes=notes,
        file=str(final),
        passing=len(passing),
    )
