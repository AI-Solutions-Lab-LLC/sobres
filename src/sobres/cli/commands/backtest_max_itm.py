"""Load ``max-itm-call`` events for ``backtest run`` (0031 design 9 and 10). Adapter only.

Events are the confirmed releases of the ``--universe-file`` names (made by
``options liquid-universe``). For each, everything the replay may read is fetched here:

* at the ``S-10`` close: the ramp history, the ``after_10bd`` expiry, the max in-the-money
  call (the highest strike below the close), the dividend window, the call's closing mid
  and from it 0028's Target Call Price;
* a mark per check from ``S-9``: with the ``intraday`` capability, ``quote_at`` at 12:00 and
  15:00 ET (the NBBO mid, else the last trade); without it, the closing mid of each session,
  labelled ``daily_close``.

The rules are in :mod:`sobres.core.backtest_lab.max_itm_call`; nothing is decided here.
"""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import asdict
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from typing import Any

from sobres.cli.context import Context
from sobres.core.backtest_lab import max_itm_call as mx
from sobres.core.backtest_lab.sampling import Candidate, sample
from sobres.core.errors import InsufficientDataError, ProviderError, SobresError, UsageError
from sobres.core.options.calendar import (
    NEW_YORK,
    SessionCalendar,
    last_closed_session,
    nyse_calendar,
    reaction_session,
    release_date,
)
from sobres.core.options.eligibility import event_as_of
from sobres.core.options.features import PriorEventIv, ramp_history
from sobres.core.options.max_itm import max_itm_strike, target_price
from sobres.core.options.models import DividendSchedule, EarningsEventVersion
from sobres.core.options.pricing import implied_vol, year_fraction
from sobres.core.options.scan_report import PriorRamp, ex_date_between
from sobres.core.options.strategy import select_expiry
from sobres.data.options.base import RequestBudget
from sobres.data.options.research import group_versions

SURVIVORSHIP = (
    "The universe was chosen by today's spreads ({date} universe file): names that were liquid "
    "in the past and are not now are left out, so results may look better than live trading."
)
DAILY_CLOSE = (
    "price_basis: daily_close. The options source has no intraday quotes, so every trade is "
    "checked once per session at the close, not at 12:00 and 15:00 ET; entries are at the "
    "report's close either way."
)
INTRADAY = (
    "price_basis: intraday (entries at the report's closing mid; exits at the NBBO mid at or "
    "before 12:00 and 15:00 ET, else the last trade)"
)
ENTRY_CLOSES = range(9, 12)
"""Sessions before the reaction whose closes can be an entry (``entry_offset`` 9 to 11)."""


def read_universe_file(path: Path) -> dict[str, Any]:
    """The ``options liquid-universe`` document, with its path and hash for the manifest."""
    try:
        raw = path.expanduser().read_bytes()
        doc = json.loads(raw.decode("utf-8"))
        tickers = [str(t) for t in doc["tickers"]]
        made = str(doc["date"])
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise UsageError(
            f"--universe-file {path} is not an `options liquid-universe` file ({exc})",
            hint="make one with: sobres options liquid-universe --out <dir>",
        ) from None
    return {
        "path": str(path),
        "date": made,
        "sha256": hashlib.sha256(raw).hexdigest(),
        "tickers": sorted(set(tickers)),
    }


def _season(day: date) -> str:
    return f"{day.year}Q{(day.month - 1) // 3 + 1}"


def _sessions(calendar: SessionCalendar, reaction: date) -> tuple[date, ...]:
    return tuple(calendar.session_before(reaction, k) for k in range(mx.SCAN_OFFSET, 0, -1))


def _placeholder(
    calendar: SessionCalendar, e: EarningsEventVersion, reason: str, sector: str | None
) -> mx.MaxItmEvent:
    reaction = reaction_session(calendar, e)
    released = release_date(e)
    return mx.MaxItmEvent(
        f"{e.security_id}-{e.fiscal_quarter}",
        e.security_id,
        released,
        _season(released),
        reaction,
        _sessions(calendar, reaction),
        exclusion=reason,
        sector=sector,
    )


def _mid(options: Any, vendor: str, day: date, budget: RequestBudget) -> float | None:
    batch = options.eod_quotes([vendor], day, budget)
    if batch.checkpoint is not None:
        raise ProviderError(batch.checkpoint.reason, provider=str(options.name))
    for o in batch.observations:
        q = o.quote
        if q.contract_id == vendor and q.bid > 0 and q.ask >= q.bid:
            return float((q.bid + q.ask) / 2.0)
    return None


def max_itm_event(
    e: EarningsEventVersion,
    priors: Sequence[EarningsEventVersion],
    *,
    sector: str | None,
    calendar: SessionCalendar,
    closes: dict[date, float],
    schedule: DividendSchedule | None,
    rates: Any,
    options: Any,
    budget: RequestBudget,
    ramps: Any,
    history_start: date,
    listed_of: Callable[[Any, str, date, date, float], list[Any]],
    prior_ramp: Callable[..., PriorRamp],
) -> mx.MaxItmEvent:
    ticker = e.security_id
    released = release_date(e)
    reaction = reaction_session(calendar, e)
    sessions = _sessions(calendar, reaction)
    scan = sessions[0]
    base: dict[str, Any] = {
        "event_id": f"{ticker}-{e.fiscal_quarter}",
        "ticker": ticker,
        "release": released,
        "season": _season(released),
        "reaction": reaction,
        "sessions": sessions,
        "sector": sector,
    }
    measured: list[PriorRamp] = []
    done = [
        p for p in priors if release_date(p) < released and reaction_session(calendar, p) <= scan
    ]
    for prior in sorted(done, key=release_date, reverse=True):
        if (
            sum(1 for m in measured if m.ramp is not None) >= 3
            or release_date(prior) < history_start
        ):
            break
        measured.append(
            ramps.get(
                (ticker, release_date(prior)),
                lambda prior=prior: prior_ramp(
                    ticker, prior, calendar, closes, schedule, rates, options, budget
                ),
            )
        )
    history = ramp_history(
        [PriorEventIv(m.release, m.iv_entry, m.iv_target) for m in measured],
        regime_start=history_start,
        cutoff=scan,
    )
    close = closes.get(scan)
    if close is None:
        return mx.MaxItmEvent(**base, exclusion="no_close")
    if history.status != "ok" or history.median_ramp is None:
        return mx.MaxItmEvent(**base, exclusion="insufficient_history")
    listed = listed_of(options, ticker, scan, released, close)
    expiry = select_expiry({c.expiry for c in listed}, released, "after_10bd", calendar)
    if expiry is None:
        return mx.MaxItmEvent(**base, exclusion="no_expiry")
    on_expiry = [c for c in listed if c.expiry == expiry]
    strike = max_itm_strike((c.strike for c in on_expiry), close)
    contract = next((c for c in on_expiry if strike is not None and c.strike == strike), None)
    if contract is None or strike is None:
        return mx.MaxItmEvent(**base, exclusion="no_strike")
    dividend = ex_date_between(schedule, scan, expiry)
    if dividend is None:
        return mx.MaxItmEvent(**base, exclusion="dividend_data_unavailable")
    if dividend:
        return mx.MaxItmEvent(**base, exclusion="dividend")
    vendor = str(contract.vendor_id)
    mid = _mid(options, vendor, scan, budget)
    if mid is None:
        return mx.MaxItmEvent(**base, exclusion="no_scan_quote")
    rate = rates.at(scan)
    iv = implied_vol(mid, close, strike, year_fraction(calendar, scan, expiry), rate).value
    if iv is None:
        return mx.MaxItmEvent(**base, exclusion="iv_unavailable")
    target = target_price(
        spot=close,
        strike=strike,
        years_target=year_fraction(calendar, sessions[-1], expiry),
        rate=rate,
        target_iv=iv + history.median_ramp / 100.0,
    )
    if target is None:
        return mx.MaxItmEvent(**base, exclusion="invalid_target_iv")
    marks: dict[mx.CheckKey, mx.Mark] = {(scan, mx.DAILY_CHECK): mx.Mark(mid, "close")}
    if options.capabilities.supports("intraday"):
        basis: mx.PriceBasis = "intraday"
        for k in ENTRY_CLOSES:
            day = calendar.session_before(reaction, k)
            if day != scan and (price := _mid(options, vendor, day, budget)) is not None:
                marks[(day, mx.DAILY_CHECK)] = mx.Mark(price, "close")
        for day in sessions[1:]:
            for label in mx.INTRADAY_CHECKS:
                hour, minute = (int(x) for x in label.split(":"))
                at = datetime.combine(day, time(hour, minute), tzinfo=NEW_YORK)
                batch = options.quote_at([vendor], at, budget)
                if batch.checkpoint is not None:
                    raise ProviderError(batch.checkpoint.reason, provider=str(options.name))
                for o in batch.observations:
                    marks[(day, label)] = mx.mark_of(o.quote.bid, o.quote.ask, o.source)
    else:
        basis = "daily_close"
        for day in sessions[1:]:
            price = _mid(options, vendor, day, budget)
            if price is not None:
                marks[(day, mx.DAILY_CHECK)] = mx.Mark(price, "daily_close")
    return mx.MaxItmEvent(
        **base,
        contract_id=vendor,
        strike=strike,
        target=target,
        marks=marks,
        price_basis=basis,
    )


def load_max_itm(
    ctx: Context,
    p: Any,
    start: date,
    end: date,
    *,
    universe: dict[str, Any],
    tools: dict[str, Any],
) -> Any:
    """``Loaded`` for a ``max-itm-call`` run; ``tools`` are the bracket loader's helpers."""
    make_loaded = tools["Loaded"]
    history_start = start - timedelta(days=548)  # three prior events and their ramp windows
    calendar = nyse_calendar(range(history_start.year - 1, end.year + 2))
    last = last_closed_session(calendar, ctx.clock())
    names = universe["tickers"]
    if p.tickers is not None:
        names = sorted(set(names) & set(p.tickers))
    if not names:
        raise InsufficientDataError("the universe file names no ticker to test")
    earnings = ctx.earnings_source()
    fetched = earnings.events(history_start, end, tickers=names)
    fetched = [v for v in fetched if v.security_id in set(names)]
    far = datetime(2100, 1, 1, tzinfo=UTC)
    latest = [k for vs in group_versions(fetched).values() if (k := event_as_of(vs, far))]
    skipped = Counter(
        "unconfirmed" if e.status != "confirmed" else "session_unknown"
        for e in latest
        if e.status != "confirmed" or e.time_uncertain
    )
    usable = [e for e in latest if e.status == "confirmed" and not e.time_uncertain]
    in_window = [
        e
        for e in usable
        if start <= release_date(e) <= end and reaction_session(calendar, e) <= last
    ]
    if not in_window:
        raise InsufficientDataError(f"no confirmed earnings events between {start} and {end}")
    cap_band = tools["cap_band"]
    admitted = tools["admit"](
        ctx,
        sorted({e.security_id for e in in_window}),
        end,
        tools["universe_config"](p.sectors, history_start, p.market, *cap_band),
    )
    events = sorted(
        (e for e in in_window if e.security_id in admitted.included),
        key=lambda e: (release_date(e), e.security_id),
    )

    def event_id(e: EarningsEventVersion) -> str:
        return f"{e.security_id}-{e.fiscal_quarter}"

    plan = sample(
        [
            Candidate(
                event_id(e),
                _season(release_date(e)),
                admitted.included[e.security_id].sector,
                admitted.included[e.security_id].market_cap,
            )
            for e in events
        ],
        per_quarter=p.sample_per_quarter,
        seed=p.seed,
    )
    chosen = {r.event_id for r in plan if r.selected}
    events = [e for e in events if event_id(e) in chosen]
    seasons = sorted({_season(release_date(e)) for e in events})
    held = set(seasons[-p.holdout_seasons :]) if p.holdout_seasons else set()
    placeholders = [
        _placeholder(calendar, e, "not_opened", admitted.included[e.security_id].sector)
        for e in events
        if _season(release_date(e)) in held
    ]
    events = [e for e in events if _season(release_date(e)) not in held]
    fetch_end = max((release_date(e) for e in events), default=start)
    tickers = sorted({e.security_id for e in events})
    closes = tools["closes"](ctx, tickers, history_start - timedelta(days=30), fetch_end)
    dividends = ctx.dividend_source()
    schedules: dict[str, DividendSchedule | None] = {}
    for t in tickers:
        try:
            schedules[t] = dividends.ex_dividends(
                t,
                history_start - timedelta(days=tools["dividend_history_days"]),
                fetch_end + timedelta(days=60),
            )
        except ProviderError as exc:
            ctx.log.warning("backtest.dividends_unavailable", ticker=t, error=str(exc))
            schedules[t] = None
    rates = tools["rate_block"](p.risk_free, end, history_start, ctx)
    options = tools["options"](ctx, closes)
    budget = RequestBudget(limit=p.max_requests)
    ramps = tools["ramp_cache"]()
    priors: dict[str, list[EarningsEventVersion]] = {}
    for e in usable:
        priors.setdefault(e.security_id, []).append(e)
    built: list[mx.MaxItmEvent] = []
    stopped: str | None = None
    for index, e in enumerate(events):
        t = e.security_id
        sector = admitted.included[t].sector
        if stopped:
            built.append(_placeholder(calendar, e, stopped, sector))
            continue
        try:
            built.append(
                max_itm_event(
                    e,
                    priors.get(t, []),
                    sector=sector,
                    calendar=calendar,
                    closes=closes.get(t, {}),
                    schedule=schedules.get(t),
                    rates=rates,
                    options=options,
                    budget=budget,
                    ramps=ramps,
                    history_start=history_start,
                    listed_of=tools["listed"],
                    prior_ramp=tools["prior_ramp"],
                )
            )
        except (SobresError, ValueError, KeyError) as exc:
            reason = "provider_error" if isinstance(exc, ProviderError) else "load_error"
            ctx.log.warning("backtest.event_failed", event_id=event_id(e), error=str(exc)[:200])
            built.append(_placeholder(calendar, e, reason, sector))
        if not budget.can_spend():
            stopped = "request_budget_exhausted"
        ctx.report_progress((index + 1) / max(1, len(events)), f"loaded {index + 1} events")
    built.extend(placeholders)
    daily = not options.capabilities.supports("intraday")
    if daily:
        ctx.log.warning("backtest.daily_close", note=DAILY_CLOSE)
    headline = [SURVIVORSHIP.format(date=universe["date"]), DAILY_CLOSE if daily else INTRADAY]
    flags = sorted(
        admitted.resolved.flags
        | {"earnings-latest-version", "retrospective", "universe-by-todays-spreads"}
        | ({"price-basis-daily-close"} if daily else set())
    )
    return make_loaded(
        events=built,
        universe={
            "universe_file": {k: universe[k] for k in ("path", "date", "sha256")},
            "names": len(tickers),
            "sectors": p.sectors,
            "market": p.market,
            "cap_min": cap_band[0],
            "cap_max": cap_band[1],
            "excluded_names": dict(Counter(admitted.excluded.values())),
            "skipped_events": dict(skipped),
            "rate": rates.payload(),
            "price_basis": "daily_close" if daily else "intraday",
        },
        flags=flags,
        notes=[],
        requests=budget.spent,
        cache_hits=getattr(options, "hits", 0),
        sample_rows=[asdict(r) for r in plan if r.quarter not in held],
        checkpoints=[],
        status=stopped or "complete",
        headline=headline,
    )
