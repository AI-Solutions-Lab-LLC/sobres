"""``sobres backtest``: named strategies, deterministic runs, statistical reports (0030).

Adapters only: load inputs through the providers, hand them to ``core.backtest_lab``,
persist through the storage port, print. No math here.
"""

from __future__ import annotations

import hashlib
import json
import math
import subprocess
import threading
import uuid
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass, field, is_dataclass, replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any, ClassVar, Literal, cast

from pydantic import Field, model_validator

from sobres.__about__ import __version__
from sobres.cli.commands.backtest_max_itm import load_max_itm, read_universe_file
from sobres.cli.commands.options import IndexName, _admit, _universe_config, parse_sectors
from sobres.cli.commands.options_scan_report import (
    DIVIDEND_HISTORY_DAYS,
    EXPIRY_LOOKAHEAD_DAYS,
    _prior_ramp,
    _rate_block,
    _standard_calls,
)
from sobres.cli.context import Context
from sobres.core.backtest_lab import bracket_call as bc
from sobres.core.backtest_lab import buy_and_hold as bh
from sobres.core.backtest_lab import max_itm_call as mx
from sobres.core.backtest_lab.harness import (
    RunResult,
    Split,
    Trial,
    best_trial,
    holdout_summary,
    kind_of,
    objective_of,
    pilot_power,
    run,
    split,
    verdict,
)
from sobres.core.backtest_lab.optimize import (
    OBJECTIVES,
    FixedOptimizer,
    GridOptimizer,
    Optimizer,
    RandomOptimizer,
)
from sobres.core.backtest_lab.params import StrategyDefinition, parse_strategy_file, sha256_text
from sobres.core.backtest_lab.power import power_report
from sobres.core.backtest_lab.report import Header, build
from sobres.core.backtest_lab.sampling import Candidate, sample
from sobres.core.backtest_lab.sequential import infeasible
from sobres.core.backtest_lab.stats import Summary, summarize
from sobres.core.backtest_lab.trades import EventOutcome, TradeRecord, combine
from sobres.core.errors import InsufficientDataError, ProviderError, SobresError, UsageError
from sobres.core.options.calendar import (
    SessionCalendar,
    last_closed_session,
    nyse_calendar,
    reaction_session,
    release_date,
)
from sobres.core.options.eligibility import event_as_of
from sobres.core.options.features import PriorEventIv, ramp_history
from sobres.core.options.models import DividendSchedule, EarningsEventVersion
from sobres.core.options.pricing import year_fraction
from sobres.core.options.scan_report import PriorRamp, bracket, ex_date_between
from sobres.core.options.strategy import select_expiry
from sobres.core.options.universe import CAP_MAX, CAP_MIN
from sobres.data.options.base import RequestBudget
from sobres.data.options.quote_cache import CachedOptionsSource
from sobres.data.options.research import STRIKE_BAND, group_versions
from sobres.data.storage.base import (
    BacktestRunRecord,
    BacktestStrategyRecord,
    BacktestTradeRecord,
    BacktestTrialRecord,
)
from sobres.registry import Params, TickerList, positional, register
from sobres.results import MessageResult, RecordsResult

DEFAULT_SEED = 20261008
DEFAULT_YEARS = 3
HOLDOUT_EMBARGO_NOTE = "21-day embargo before the first held-out event (0018 MIN_EMBARGO_DAYS)"
STRIKE_BAND_REPORT = STRIKE_BAND
GROUP_OF = {"Largest ITM": "ITM", "Smallest OTM": "OTM"}
LEAKAGE: tuple[tuple[str, str, str], ...] = (
    (
        "Strategy reads only through a point-in-time view",
        "enforced",
        "tests/core/test_backtest_lab.py::test_bh8_read_after_cutoff_raises",
    ),
    (
        "Post-cutoff data cannot change an entry decision",
        "property-tested",
        "::test_bh9_perturbing_post_cutoff_data_changes_no_decision",
    ),
    (
        "Entry fills strictly after the cutoff session",
        "enforced",
        "::test_bh10_fill_is_never_on_the_cutoff_session",
    ),
    (
        "Bracket and target price chosen from report-date data only",
        "by construction",
        "core/backtest_lab/bracket_call.py::target_price",
    ),
    (
        "Ramp uses only prior events completed before the report date",
        "by construction",
        "core/options/features.py::ramp_history (cutoff = report date)",
    ),
    (
        "Optimizer never sees held-out seasons",
        "enforced",
        "::test_bh25_optimizer_never_sees_holdout_events",
    ),
    (
        "Selection events within 21 days of the held-out block purged",
        "enforced",
        "core/backtest_lab/harness.py::split",
    ),
    ("Held-out seasons opened once", "enforced", "tests/cli/test_backtest.py::test_bh35"),
    ("Multiplicity across trials", "reported", "reality check, deflated Sharpe, PBO"),
)
CAVEATS: tuple[str, ...] = (
    "Index membership is today's list (survivorship bias): names that left the index are "
    "missing, names that joined late are included for seasons before they joined.",
    "Market cap and sector are today's values (cap-as-of-today, sector-as-of-today).",
    "Earnings dates are the calendar's latest version of each event, not the version known "
    "at the cutoff; only confirmed events with a known BMO/AMC session are used.",
    "Fills use historical close quotes. Legacy cached timestamps cannot be verified; no intraday "
    "fills, no queue position, one contract per leg.",
    "Unresolved events (no quote on a needed session) are not in the means; the report also "
    "gives a bound retaining realized legs and losing the debit of unresolved funded legs.",
)


# --------------------------------------------------------------------------- #
# Strategy commands
# --------------------------------------------------------------------------- #


class StrategyTable(RecordsResult):
    column_kinds: ClassVar[dict[str, str]] = {"version": "int"}


def _definition(record: BacktestStrategyRecord) -> StrategyDefinition:
    return replace(parse_strategy_file(record.spec_text), version=record.version)


def _strategy_row(r: BacktestStrategyRecord) -> dict[str, Any]:
    return {
        "name": r.name,
        "version": r.version,
        "kind": r.kind,
        "instrument": r.instrument,
        "title": r.title,
        "parameters": ", ".join(f"{n}={v}" for n, v in r.params),
        "spec_sha256": r.spec_sha256[:12],
        "retired": "yes" if r.retired_at else "no",
    }


class StrategyAddParams(Params):
    file: Path = positional(description="Strategy file (TOML) to store. See strategies/.")
    new_version: bool = Field(
        default=False,
        description="Store an edited file as the next version of an existing name. Default "
        "off: a changed file under a stored name is refused, so old results keep their file.",
    )


@register(
    "backtest.strategy.add",
    "Store a named strategy (file, hash, up to ten parameters) before it is tested.",
    result=StrategyTable,
    example="backtest strategy add strategies/bracket-call-v1.toml",
)
def strategy_add(p: StrategyAddParams, ctx: Context) -> StrategyTable:
    if not p.file.is_file():
        raise UsageError(f"{p.file} is not a file")
    text = p.file.read_text(encoding="utf-8")
    definition = parse_strategy_file(text)
    kind_of(definition)
    store = ctx.storage.backtests
    existing = store.get_strategy(definition.name)
    version = definition.version
    if existing is not None:
        if existing.spec_sha256 == definition.spec_sha256:
            return StrategyTable(
                rows=[_strategy_row(existing)], columns=list(_strategy_row(existing))
            )
        if not p.new_version:
            raise UsageError(
                f"strategy {definition.name} v{existing.version} exists with a different file",
                hint="pass --new-version to store it as the next version",
            )
        version = existing.version + 1
    record = BacktestStrategyRecord(
        id=hashlib.sha256(f"{definition.name}:{version}".encode()).hexdigest()[:16],
        name=definition.name,
        version=version,
        kind=definition.kind,
        instrument=definition.instrument,
        title=definition.title,
        description=definition.description,
        spec_text=text,
        spec_sha256=definition.spec_sha256,
        params=tuple((s.name, str(s.default)) for s in definition.params),
        param_space={s.name: [str(v) for v in s.grid()] for s in definition.params},
    )
    saved = store.add_strategy(record)
    return StrategyTable(rows=[_strategy_row(saved)], columns=list(_strategy_row(saved)))


class StrategyListParams(Params):
    include_retired: bool = Field(default=False, description="Also list retired strategies.")


@register("backtest.strategy.list", "List stored strategies.", result=StrategyTable)
def strategy_list(p: StrategyListParams, ctx: Context) -> StrategyTable:
    rows = [
        _strategy_row(r)
        for r in ctx.storage.backtests.list_strategies(include_retired=p.include_retired)
    ]
    return StrategyTable(rows=rows, columns=list(rows[0]) if rows else [])


class StrategyNameParams(Params):
    name: str = positional(description="Strategy name.")
    version: int | None = Field(default=None, description="Version. Default: the latest.")


def _get_strategy(ctx: Context, name: str, version: int | None) -> BacktestStrategyRecord:
    record = ctx.storage.backtests.get_strategy(name, version)
    if record is None:
        raise UsageError(
            f"no strategy named {name!r}" + (f" version {version}" if version else ""),
            hint="add it first: sobres backtest strategy add strategies/<name>.toml",
        )
    return record


@register(
    "backtest.strategy.show",
    "Show one strategy, its file and parameters.",
    result=StrategyTable,
    example="backtest strategy show bracket-call-v1",
)
def strategy_show(p: StrategyNameParams, ctx: Context) -> StrategyTable:
    r = _get_strategy(ctx, p.name, p.version)
    rows = [
        {"param": n, "as_is": v, "space": ", ".join(r.param_space.get(n, []))} for n, v in r.params
    ]
    table = StrategyTable(rows=rows, columns=["param", "as_is", "space"])
    table.provenance.notes = [
        f"{r.name} v{r.version}: {r.title}",
        r.description,
        f"spec sha256 {r.spec_sha256}",
    ]
    return table


class StrategyRetireParams(Params):
    name: str = positional(description="Strategy name. Every version is retired.")


@register(
    "backtest.strategy.retire",
    "Retire a strategy; its runs stay readable.",
    result=MessageResult,
    emits_data=False,
    example="backtest strategy retire bracket-call-v1",
)
def strategy_retire(p: StrategyRetireParams, ctx: Context) -> MessageResult:
    _get_strategy(ctx, p.name, None)
    ctx.storage.backtests.retire_strategy(p.name)
    return MessageResult(message=f"{p.name} is retired; its runs stay readable")


# --------------------------------------------------------------------------- #
# Loading inputs
# --------------------------------------------------------------------------- #


@dataclass
class Loaded:
    events: list[Any]
    universe: dict[str, Any]
    flags: list[str]
    notes: list[str] = field(default_factory=list)
    requests: int = 0
    cache_hits: int = 0
    sample_rows: list[dict[str, Any]] = field(default_factory=list)
    checkpoints: list[dict[str, Any]] = field(default_factory=list)
    status: str = "complete"
    headline: list[str] = field(default_factory=list)
    """Statements the report's first section carries (0031 MX13, MX14)."""


def _jsonable(value: Any) -> Any:
    if is_dataclass(value) and not isinstance(value, type):
        return {k: _jsonable(v) for k, v in asdict(value).items()}
    if isinstance(value, dict):
        return {str(k): _jsonable(v) for k, v in sorted(value.items(), key=lambda kv: str(kv[0]))}
    if isinstance(value, list | tuple):
        return [_jsonable(v) for v in value]
    if isinstance(value, datetime):
        return value.astimezone(UTC).isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError("nonfinite analysis value")
        return value
    return value


def fingerprint(events: Sequence[Any]) -> str:
    def analytic(value: Any) -> Any:
        if isinstance(value, dict):
            return {k: analytic(v) for k, v in value.items() if k != "source"}
        if isinstance(value, list):
            return [analytic(v) for v in value]
        return value

    text = json.dumps(
        analytic([_jsonable(e) for e in events]),
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _closes(
    ctx: Context, names: Sequence[str], start: date, end: date
) -> dict[str, dict[date, float]]:
    out: dict[str, dict[date, float]] = {}
    for name in names:
        try:
            out[name] = dict(ctx.underlying_closes(name, start, end))
        except SobresError as exc:
            ctx.log.warning("backtest.closes_unavailable", ticker=name, error=str(exc))
            out[name] = {}
    return out


def _options(ctx: Context, closes: dict[str, dict[date, float]]) -> Any:
    world = ctx._options_world()
    if world is not None or "options" in ctx.sources:
        inner = ctx.options_source()
    else:
        from sobres.data.options.registry import build_options_source
        from sobres.settings import OPTIONS_PROVIDER

        def close_on(ticker: str, session: date) -> float:
            value = closes.get(ticker, {}).get(session)
            if value is None:
                raise InsufficientDataError(f"no {ticker} close on {session}")
            return value

        inner = build_options_source(
            str(ctx.config.get(OPTIONS_PROVIDER.key)),
            ctx._massive_key(),
            underlying_close=close_on,
            policy=ctx.retry_policy(),
            sleep=ctx.sleep,
        )
    return CachedOptionsSource(inner, ctx.storage.observations, today=ctx.today)


def _listed(options: Any, ticker: str, session: date, release: date, spot: float) -> list[Any]:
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


class _RampCache:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._done: dict[tuple[str, date], PriorRamp] = {}

    def get(self, key: tuple[str, date], make: Callable[[], PriorRamp]) -> PriorRamp:
        with self._lock:
            if key in self._done:
                return self._done[key]
        value = make()
        with self._lock:
            self._done.setdefault(key, value)
            return self._done[key]


def _bracket_event(
    event: EarningsEventVersion,
    priors: Sequence[EarningsEventVersion],
    *,
    sector: str | None,
    calendar: SessionCalendar,
    closes: dict[date, float],
    schedule: DividendSchedule | None,
    rates: Any,
    options: Any,
    budget: RequestBudget,
    ramps: _RampCache,
    history_start: date,
) -> bc.BracketEvent:
    ticker = event.security_id
    released = release_date(event)
    reaction = reaction_session(calendar, event)
    sessions = tuple(calendar.session_before(reaction, k) for k in range(bc.REPORT_OFFSET, 0, -1))
    report = sessions[0]
    season = f"{released.year}Q{(released.month - 1) // 3 + 1}"
    base: dict[str, Any] = {
        "event_id": f"{ticker}-{event.fiscal_quarter}",
        "ticker": ticker,
        "release": released,
        "season": season,
        "reaction": reaction,
        "sessions": sessions,
        "closes": {d: closes[d] for d in sessions if d in closes},
        "sector": sector,
    }
    measured: list[PriorRamp] = []
    done = [
        e for e in priors if release_date(e) < released and reaction_session(calendar, e) <= report
    ]
    for prior in sorted(done, key=release_date, reverse=True):
        if sum(1 for m in measured if m.ramp is not None) >= 3:
            break
        if release_date(prior) < history_start:
            break
        measured.append(
            ramps.get(
                (ticker, release_date(prior)),
                lambda prior=prior: _prior_ramp(
                    ticker, prior, calendar, closes, schedule, rates, options, budget
                ),  # type: ignore[misc]
            )
        )
    history = ramp_history(
        [PriorEventIv(m.release, m.iv_entry, m.iv_target) for m in measured],
        regime_start=history_start,
        cutoff=report,
    )
    close = closes.get(report)
    if close is None:
        return bc.BracketEvent(**base, exclusion="no_close")
    if history.status != "ok":
        return bc.BracketEvent(**base, exclusion="insufficient_history")
    listed = _listed(options, ticker, report, released, close)
    expiry = select_expiry({c.expiry for c in listed}, released, "after_10bd", calendar)
    if expiry is None:
        return bc.BracketEvent(
            **base,
            exclusion="no_expiry",
            median_ramp=history.median_ramp,
        )
    on_expiry = [c for c in listed if c.expiry == expiry]
    found = bracket((c.strike for c in on_expiry), close)
    contracts = {}
    for group, label in GROUP_OF.items():
        k = found.strike(group)
        match = next((c for c in on_expiry if k is not None and c.strike == k), None)
        if match is not None:
            contracts[label] = match
    quotes: dict[str, dict[date, bc.Quote]] = {label: {} for label in contracts}
    ids = {c.vendor_id: label for label, c in contracts.items()}
    for day in sessions:
        if not ids:
            break
        batch = options.eod_quotes(sorted(ids), day, budget)
        if batch.checkpoint is not None:
            raise ProviderError(batch.checkpoint.reason, provider=str(options.name))
        for o in batch.observations:
            q = o.quote
            known_timestamp = "legacy-cache-timestamp-unknown" not in q.source
            lag = (calendar.close_at(day) - q.quoted_at).total_seconds()
            if known_timestamp and not 0 <= lag <= 15 * 60:
                continue
            quotes[ids[q.contract_id]][day] = bc.Quote(
                float(q.bid),
                float(q.ask),
                q.iv,
                q.quoted_at if known_timestamp else None,
                q.bid_size,
                q.ask_size,
                q.source,
            )
    legs = tuple(
        bc.Leg(label, c.vendor_id, float(c.strike), quotes[label])
        for label, c in sorted(contracts.items())
    )
    return bc.BracketEvent(
        **base,
        legs=legs,
        expiry=expiry,
        years={d: year_fraction(calendar, d, expiry) for d in sessions},
        rate=rates.at(report),
        median_ramp=history.median_ramp,
        dividend_in_window=ex_date_between(schedule, report, expiry),
    )


def _load_bracket(
    ctx: Context, p: BacktestRunParams, start: date, end: date, *, open_holdout: bool = False
) -> Loaded:
    history_start = start - timedelta(days=548)  # three prior events and their ramp windows
    calendar = nyse_calendar(range(history_start.year - 1, end.year + 2))
    last = last_closed_session(calendar, ctx.clock())
    earnings = ctx.earnings_source()
    members_of = None if p.tickers is not None else ctx.index_members(p.index)
    wanted = (
        sorted(set(p.tickers))
        if p.tickers is not None
        else (None if members_of is None else sorted(members_of.tickers))
    )
    fetched = earnings.events(history_start, end, tickers=wanted)
    if members_of is not None:
        fetched = [v for v in fetched if members_of.contains(v.security_id)]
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
    names = sorted({e.security_id for e in in_window})
    if not names:
        raise InsufficientDataError(f"no confirmed earnings events between {start} and {end}")
    universe = _universe_config(p.sectors, history_start, p.market, p.cap_min, p.cap_max)
    admitted = _admit(ctx, names, end, universe)
    events = sorted(
        (e for e in in_window if e.security_id in admitted.included),
        key=lambda e: (release_date(e), e.security_id),
    )

    def event_id(e: EarningsEventVersion) -> str:
        return f"{e.security_id}-{e.fiscal_quarter}"

    def season(e: EarningsEventVersion) -> str:
        r = release_date(e)
        return f"{r.year}Q{(r.month - 1) // 3 + 1}"

    plan = sample(
        [
            Candidate(
                event_id(e),
                season(e),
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
    seasons = sorted({season(e) for e in events})
    held_seasons = set(seasons[-p.holdout_seasons :]) if p.holdout_seasons else set()
    placeholders = []
    for e in events:
        if (season(e) in held_seasons) != open_holdout:
            reaction = reaction_session(calendar, e)
            placeholders.append(
                bc.BracketEvent(
                    event_id(e),
                    e.security_id,
                    release_date(e),
                    season(e),
                    reaction,
                    tuple(calendar.session_before(reaction, k) for k in range(11, 0, -1)),
                    {},
                    exclusion="not_opened",
                    sector=admitted.included[e.security_id].sector,
                )
            )
    events = [e for e in events if (season(e) in held_seasons) == open_holdout]
    # Only request closes through the selection boundary. Outcomes in unopened quarters
    # are represented by their predeclared calendar, never loaded for optimization.
    fetch_end = max((release_date(e) for e in events), default=start)
    tickers = sorted({e.security_id for e in events})
    ctx.log.info("backtest.load", events=len(events), names=len(tickers))
    closes = _closes(ctx, tickers, history_start - timedelta(days=30), fetch_end)
    dividends = ctx.dividend_source()
    schedules: dict[str, DividendSchedule | None] = {}
    for t in tickers:
        try:
            schedules[t] = dividends.ex_dividends(
                t,
                history_start - timedelta(days=DIVIDEND_HISTORY_DAYS),
                fetch_end + timedelta(days=60),
            )
        except ProviderError as exc:
            ctx.log.warning("backtest.dividends_unavailable", ticker=t, error=str(exc))
            schedules[t] = None
    rates = _rate_block(p.risk_free, end, history_start, ctx)
    options = _options(ctx, closes)
    budget = RequestBudget(limit=p.max_requests)
    ramps = _RampCache()
    priors: dict[str, list[EarningsEventVersion]] = {}
    for e in usable:
        priors.setdefault(e.security_id, []).append(e)
    done = [0]
    lock = threading.Lock()

    def one(e: EarningsEventVersion) -> bc.BracketEvent:
        t = e.security_id
        try:
            built = _bracket_event(
                e,
                priors.get(t, []),
                sector=admitted.included[t].sector,
                calendar=calendar,
                closes=closes.get(t, {}),
                schedule=schedules.get(t),
                rates=rates,
                options=options,
                budget=budget,
                ramps=ramps,
                history_start=history_start,
            )
        except (SobresError, ValueError, KeyError) as exc:
            reason = "provider_error" if isinstance(exc, ProviderError) else "load_error"
            ctx.log.warning(
                "backtest.event_failed", event_id=f"{t}-{e.fiscal_quarter}", error=str(exc)[:200]
            )
            reaction = reaction_session(calendar, e)
            sessions = tuple(calendar.session_before(reaction, k) for k in range(11, 0, -1))
            r = release_date(e)
            built = bc.BracketEvent(
                f"{t}-{e.fiscal_quarter}",
                t,
                r,
                f"{r.year}Q{(r.month - 1) // 3 + 1}",
                reaction,
                sessions,
                {},
                exclusion=reason,
                sector=admitted.included[t].sector,
            )
        with lock:
            done[0] += 1
            if done[0] % 25 == 0 or done[0] == len(events):
                ctx.log.info(
                    "backtest.progress",
                    built=done[0],
                    of=len(events),
                    requests=budget.spent,
                    cache_hits=options.hits,
                )
                ctx.report_progress(done[0] / max(1, len(events)), f"loaded {done[0]} events")
        return built

    built: list[bc.BracketEvent] = []
    checks: list[dict[str, Any]] = []
    stopped: str | None = None
    definition = _definition(_get_strategy(ctx, p.name, p.version))
    for quarter in sorted({season(e) for e in events}):
        batch = [e for e in events if season(e) == quarter]
        for e in batch:
            if stopped:
                reaction = reaction_session(calendar, e)
                built.append(
                    bc.BracketEvent(
                        event_id(e),
                        e.security_id,
                        release_date(e),
                        season(e),
                        reaction,
                        tuple(calendar.session_before(reaction, k) for k in range(11, 0, -1)),
                        {},
                        exclusion=stopped,
                        sector=admitted.included[e.security_id].sector,
                    )
                )
            else:
                built.append(one(e))
                if not budget.can_spend():
                    stopped = "request_budget_exhausted"
        if stopped:
            continue
        resolved = sum(bc.simulate(e, definition.as_is()).status == "resolved" for e in built)
        remaining = len(events) - len(built)
        decision = "continue"
        if (
            p.monitor != "off"
            and p.optimizer == "none"
            and infeasible(resolved, remaining, p.min_trades)
        ):
            stopped = decision = "feasibility_futility"
        checks.append(
            dict(
                quarter=quarter,
                completed=len(built),
                resolved=resolved,
                remaining=remaining,
                requests=budget.spent,
                decision=decision,
            )
        )
        ctx.report_progress(
            len(built) / max(1, len(events)),
            f"{quarter}: {resolved} resolved; {remaining} candidates left; {decision}",
        )
    built.extend(placeholders)
    flags = sorted(
        admitted.resolved.flags
        | {
            "index-as-of-today",
            "earnings-latest-version",
            "retrospective",
            "legacy-quote-timestamps-unverified",
        }
    )
    notes = [members_of.note()] if members_of is not None else []
    return Loaded(
        built,
        {
            "index": p.index if p.tickers is None else "tickers",
            "sectors": p.sectors,
            "market": p.market,
            "cap_min": p.cap_min,
            "cap_max": p.cap_max,
            "names": len(tickers),
            "excluded_names": dict(Counter(admitted.excluded.values())),
            "skipped_events": dict(skipped),
            "rate": rates.payload(),
        },
        flags,
        notes,
        budget.spent,
        options.hits,
        [asdict(r) for r in plan if (r.quarter in held_seasons) == open_holdout],
        checks,
        stopped or "complete",
    )


def _load_equity(ctx: Context, p: BacktestRunParams, start: date, end: date) -> Loaded:
    if p.tickers is None:
        raise UsageError("buy-and-hold needs --tickers")
    calendar = nyse_calendar(range(start.year - 1, end.year + 2))
    closes = _closes(ctx, sorted(set(p.tickers)), start, end)
    events: list[bh.EquityEvent] = []
    for t in sorted(set(p.tickers)):
        days = tuple(sorted(d for d in closes[t] if start <= d <= end))
        # one event per calendar month: cutoff on the month's first session
        firsts = sorted(
            {
                min(d for d in days if (d.year, d.month) == (y, m))
                for y, m in {(d.year, d.month) for d in days}
            }
        )
        for cutoff in firsts:
            after = tuple(d for d in days if d >= cutoff)
            season = f"{cutoff.year}Q{(cutoff.month - 1) // 3 + 1}"
            events.append(
                bh.EquityEvent(f"{t}-{cutoff.isoformat()}", t, season, cutoff, after, closes[t])
            )
    del calendar
    return Loaded(list(events), {"tickers": sorted(set(p.tickers))}, [], [], 0, 0)


# --------------------------------------------------------------------------- #
# Runs
# --------------------------------------------------------------------------- #


class BacktestTable(RecordsResult):
    column_kinds: ClassVar[dict[str, str]] = {
        "n": "int",
        "mean": "return",
        "p25": "return",
        "p50": "return",
        "p75": "return",
        "p95": "return",
        "objective": "value",
    }
    run_id: str = ""
    report_path: str | None = None
    verdict: str = ""
    failing: list[str] = Field(default_factory=list)
    summary: dict[str, Any] = Field(default_factory=dict)


_START = (
    "First release date. Default: three years before --end, about twelve earnings seasons, "
    "enough for ten selection seasons and two held out."
)


class BacktestRunParams(Params):
    name: str = positional(description="Stored strategy name (add it first).")
    version: int | None = Field(default=None, description="Strategy version. Default latest.")
    replay_run: str | None = Field(
        default=None,
        description=(
            "Replay a retained selection snapshot without provider calls; "
            "the source frame, weights and split remain frozen."
        ),
    )
    start: date | None = Field(default=None, description=_START)
    end: date | None = Field(default=None, description="Last release date. Default: today.")
    index: IndexName = Field(
        default="sp500",
        description="Index the universe starts from. Default sp500: about 500 names across "
        "every sector, so a few years give well over 500 events. Membership is today's list.",
    )
    sectors: str = Field(default="all", description="GICS sectors, comma separated. Default all.")
    market: Literal["us", "any"] = Field(default="us", description="Listing venues. Default us.")
    cap_min: float = Field(
        default=CAP_MIN,
        description="Market-cap floor. Default 5e9; max-itm-call applies none unless set (0031).",
    )
    cap_max: float | None = Field(
        default=CAP_MAX,
        description="Market-cap ceiling. Default 200e9; max-itm-call applies none unless set.",
    )
    tickers: TickerList | None = Field(default=None, description="Restrict to these tickers.")
    universe_file: Path | None = Field(
        default=None,
        description=(
            "An `options liquid-universe` file: only its tickers are tested. Required by "
            "max-itm-call strategies (0031); ignored by the others. Default none."
        ),
    )
    holdout_seasons: int = Field(
        default=2, ge=0, description="Latest seasons kept from the search. Default 2."
    )
    optimizer: Literal["none", "grid", "random", "optuna"] = Field(
        default="none",
        description="Search. Default none: the strategy as stored, one trial. optuna needs "
        'pip install "sobres[backtest]".',
    )
    trials: int = Field(
        default=1,
        ge=1,
        description="Trial attempts including baseline. Default 1; pass a budget for a search.",
    )
    objective: str = Field(
        default="mean_return_lcb",
        description=(
            "What the search maximizes. Default mean_return_lcb: the 10th percentile of the "
            "bootstrap mean return, so a lucky few trades do not win."
        ),
    )
    seed: int = Field(default=DEFAULT_SEED, description=f"Seed. Default {DEFAULT_SEED}.")
    min_trades: int = Field(
        default=200, ge=1, description="Resolved events a trial needs to be ranked. Default 200."
    )
    resamples: int = Field(default=10_000, ge=100, description="Bootstrap draws. Default 10000.")
    max_requests: int = Field(
        default=1000,
        ge=0,
        description=(
            "Option quote request cap, including warm-up and retries. Metadata "
            "calls are not yet metered."
        ),
    )
    data_mode: Literal["strict", "retrospective"] = Field(
        default="strict",
        description=(
            "Strict requires historical constituent/cap/sector and earnings "
            "vintages. Current providers need explicit retrospective mode."
        ),
    )
    sample_per_quarter: int = Field(
        default=150,
        ge=0,
        description=(
            "Outcome-blind candidates per quarter. Zero: census; no replacement for missing data."
        ),
    )
    monitor: Literal["off", "futility", "both"] = Field(
        default="futility",
        description=(
            "Quarterly progress and deterministic feasibility stopping. Statistical "
            "e-process requires a validated portfolio series; never uses event "
            "returns."
        ),
    )
    max_events: int | None = Field(
        default=None,
        ge=1,
        description=(
            "Deprecated: rejected because the first N events is a biased sample. "
            "Use --sample-per-quarter."
        ),
    )
    workers: int = Field(
        default=1,
        ge=1,
        le=1,
        description="Sequential loading preserves hard quote-budget and checkpoint order.",
    )
    risk_free: float | None = Field(default=None, description="Annual risk-free override.")
    out: Path | None = Field(
        default=None,
        description=(
            "Directory for the markdown report. Default: the artifacts folder beside the "
            "database; from the sobres repo pass runs/backtest."
        ),
    )
    vary_costs: bool = Field(
        default=False,
        description="Let the search change cost assumptions (fill). Default off: every searched "
        "trial pays ask in and bid out; the as-is strategy is also scored at each other fill "
        "to show what the spread costs, and only ask/bid trials can be ranked best.",
    )
    keep_trades: Literal["all", "best"] = Field(
        default="all",
        description=("Trades stored per trial. Default all, needed to regenerate the report."),
    )

    @model_validator(mode="after")
    def _check(self) -> BacktestRunParams:
        if self.objective not in OBJECTIVES:
            raise ValueError(f"--objective must be one of {', '.join(OBJECTIVES)}")
        if self.max_events is not None:
            raise ValueError("--max-events is biased; use --sample-per-quarter")
        if self.optimizer == "none" and "trials" in self.model_fields_set and self.trials > 1:
            raise ValueError("--optimizer none accepts only one trial")
        if self.keep_trades != "all":
            raise ValueError("all trades are required for reproducible report bundles")
        parse_sectors(self.sectors)
        if self.start and self.end and self.start > self.end:
            raise ValueError("--start is after --end")
        return self


def _window(p: BacktestRunParams, ctx: Context) -> tuple[date, date]:
    today = ctx.today()
    quarter_start = date(today.year, 3 * ((today.month - 1) // 3) + 1, 1)
    end = p.end or (quarter_start - timedelta(days=1))
    start = p.start or date(end.year - DEFAULT_YEARS + (end.month == 12), end.month % 12 + 1, 1)
    return start, end


def _optimizer(p: BacktestRunParams, d: StrategyDefinition) -> Optimizer:
    fixed = dict(kind_of(d).honest) if not p.vary_costs else {}
    specs = tuple(
        (
            replace(
                s,
                kind="categorical",
                default=fixed[s.name],
                choices=(fixed[s.name],),
                low=None,
                high=None,
                step=None,
            )
            if s.name in fixed
            else s
        )
        for s in d.params
    )
    as_is = {**d.as_is(), **fixed}
    if p.optimizer == "grid":
        size = math.prod(len(s.grid()) for s in specs)
        if p.trials < size:
            raise UsageError(
                f"grid has {size} candidates; --trials cannot truncate it; use random or optuna"
            )
        return GridOptimizer(specs, as_is)
    if p.optimizer == "random":
        return RandomOptimizer(specs, as_is, p.seed)
    if p.optimizer == "optuna":
        from sobres.solvers.optuna_tpe import OptunaTPE

        return OptunaTPE(specs, as_is, p.seed)
    return FixedOptimizer(as_is)


def _git_sha() -> str:
    try:
        out = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
            cwd=Path(__file__).parent,
        )
    except (OSError, subprocess.SubprocessError):
        return "unknown"
    return out.stdout.strip() or "unknown"


def _trade_rows(trial_id: str, outcomes: Sequence[EventOutcome]) -> list[BacktestTradeRecord]:
    rows: list[BacktestTradeRecord] = []
    for o in outcomes:
        trades: Sequence[TradeRecord] = o.trades or (
            TradeRecord(
                o.event_id,
                o.ticker,
                o.release,
                o.season,
                "-",
                "-",
                o.release,
                None,
                None,
                None,
                None,
                0.0,
                None,
                None,
                None,
                "excluded",
                o.reason,
            ),
        )
        for t in trades:
            rows.append(
                BacktestTradeRecord(
                    id=f"{trial_id}:{t.event_id}:{t.leg}",
                    trial_id=trial_id,
                    event_id=t.event_id,
                    ticker=t.ticker,
                    release_date=t.release,
                    season=t.season,
                    leg=t.leg,
                    contract=t.instrument_id,
                    cutoff_date=t.cutoff,
                    status=t.status,
                    fees=t.fees,
                    entry_date=t.entry_date,
                    exit_date=t.exit_date,
                    entry_price=t.entry_price,
                    exit_price=t.exit_price,
                    net_pnl=t.net_pnl,
                    return_on_debit=t.return_on_debit,
                    exit_rule=t.exit_rule,
                    reason=t.reason,
                    bs_target_price=t.target_price,
                    sector=o.sector,
                    debit=t.debit,
                )
            )
    return rows


def _outcomes(rows: Sequence[BacktestTradeRecord]) -> list[EventOutcome]:
    by_event: dict[str, list[BacktestTradeRecord]] = {}
    for r in rows:
        by_event.setdefault(r.event_id, []).append(r)
    out = []
    for event_id, group in by_event.items():
        first = group[0]
        trades = [
            TradeRecord(
                r.event_id,
                r.ticker,
                r.release_date,
                r.season,
                r.leg,
                r.contract,
                r.cutoff_date,
                r.entry_date,
                r.exit_date,
                r.entry_price,
                r.exit_price,
                r.fees,
                r.net_pnl,
                r.return_on_debit,
                r.exit_rule,
                cast(Any, r.status),
                r.reason,
                r.bs_target_price,
                r.debit,
            )
            for r in group
            if r.leg != "-"
        ]
        if not trades:
            out.append(
                EventOutcome(
                    event_id,
                    first.ticker,
                    first.release_date,
                    first.season,
                    None,
                    "excluded",
                    first.reason,
                    (),
                    first.sector,
                )
            )
        else:
            out.append(
                combine(
                    event_id, first.ticker, first.release_date, first.season, trades, first.sector
                )
            )
    return out


def _trial_record(
    run_id: str, t: Trial, d: StrategyDefinition, split_name: str
) -> BacktestTrialRecord:
    s = t.summary
    q = s.quantiles
    return BacktestTrialRecord(
        id=f"{run_id}:{split_name}:{t.number}",
        run_id=run_id,
        number=t.number,
        split=split_name,
        state=t.state,
        params=tuple((k, str(t.params[k])) for k in (x.name for x in d.params)),
        n_events=s.n_events,
        n_trades=s.n_trades,
        values={
            "mean_return": s.mean,
            "sd_return": s.sd,
            "p05": q.get("p05"),
            "p25": q.get("p25"),
            "p50": q.get("p50"),
            "p75": q.get("p75"),
            "p95": q.get("p95"),
            "ci_low": s.ci_low,
            "ci_high": s.ci_high,
            "p_value": s.p_value,
            "win_rate": s.win_rate,
            "sharpe": s.sharpe_season,
            "max_drawdown": s.max_drawdown,
            "cvar05": s.cvar05,
            "expected_pnl": s.mean_pnl,
            "objective": t.objective,
        },
        metrics=cast(dict[str, Any], _jsonable(s.as_dict())),
    )


def _rebuild(
    ctx: Context, run_rec: BacktestRunRecord
) -> tuple[RunResult, StrategyDefinition, tuple[Trial, Any] | None]:
    record = ctx.storage.backtests.strategy_by_id(run_rec.strategy_id)
    if record is None:
        raise UsageError(f"run {run_rec.id} names a strategy that no longer exists")
    d = _definition(record)
    stored = ctx.storage.backtests.trials(run_rec.id)
    trials: list[Trial] = []
    holdout: tuple[Trial, Any] | None = None
    resamples = int(run_rec.summary.get("resamples", 10_000))
    for tr in stored:
        outcomes = _outcomes(ctx.storage.backtests.trades(tr.id))
        params = d.coerce(dict(tr.params))
        summary = (
            Summary(**tr.metrics)
            if run_rec.summary.get("analysis_version") == 2
            else summarize(outcomes, seed=run_rec.seed, resamples=resamples)
        )
        obj = (
            tr.values.get("objective")
            if run_rec.summary.get("analysis_version") == 2
            else objective_of(summary, run_rec.objective, int(run_rec.summary.get("min_trades", 1)))
        )
        trial = Trial(tr.number, params, outcomes, summary, obj, tr.state)
        if tr.split == "holdout":
            holdout = (trial, summary)
        else:
            trials.append(trial)
    trials.sort(key=lambda t: t.number)
    if not trials:
        raise UsageError(f"run {run_rec.id} has no stored trials")
    best = best_trial(trials, kind_of(d))
    parts = Split(
        (),
        (),
        run_rec.selection_seasons,
        run_rec.holdout_seasons,
        tuple(run_rec.summary.get("purged", [])),
    )
    overfit = None
    result = RunResult(
        d,
        parts,
        trials,
        best,
        trials[0],
        pilot_power(trials[0].outcomes),
        overfit,
        run_rec.seed,
        run_rec.objective,
        run_rec.optimizer,
    )
    return result, d, holdout


def _render(ctx: Context, run_rec: BacktestRunRecord) -> str:
    result, _, holdout = _rebuild(ctx, run_rec)
    header = Header(
        run_id=run_rec.id,
        created=run_rec.started_at.strftime("%Y-%m-%d %H:%M"),
        window=(run_rec.window_start.isoformat(), run_rec.window_end.isoformat()),
        universe=", ".join(
            f"{k} {v}"
            for k, v in sorted(run_rec.universe.items())
            if k not in ("rate", "excluded_names", "skipped_events")
        ),
        data_flags=run_rec.flags,
        data_fingerprint=run_rec.data_fingerprint,
        sobres_version=run_rec.sobres_version,
        git_sha=run_rec.git_sha,
        requests=run_rec.summary.get("requests"),
        headline=run_rec.summary.get("headline", []),
        notes=[
            *CAVEATS,
            *run_rec.summary.get("notes", []),
            *(
                ["held-out seasons reopened: results are contaminated"]
                if run_rec.holdout_contaminated
                else []
            ),
        ],
    )
    v = verdict(result, None if holdout is None else holdout[1])
    v = replace(v, failing=(*v.failing, *(f"data limitation: {f}" for f in run_rec.flags)))
    text = build(result, header, v, holdout=holdout, leakage=())
    return (
        text
        + "\n## 12. Sampling and monitoring\n\n"
        + (
            f"Data mode: {run_rec.summary.get('data_mode', 'legacy-retrospective')}. "
            "See [sample.md](sample.md) for candidate inclusion probabilities and weights. "
            "Weighting represents the sampled frame, not historical index members "
            "missing from it.\n\n"
            "Statistical early stopping is unavailable without a validated quarterly portfolio "
            "series; event means and ordinary p-values never trigger it. Deterministic feasibility "
            "and quote-budget stops remain active. Stopped runs are incomplete and unranked.\n\n"
            f"Run status: `{run_rec.status}`.\n\n"
        )
        + "```json\n"
        + json.dumps(run_rec.summary.get("checkpoints", []), indent=2)
        + "\n```\n\n## 13. Reproduce and query\n\n"
        + f"`sobres backtest report {run_rec.id}` restores the stored revision bytes. "
        + "[SQL queries](queries.sql); [trials](trials.md); [bundle index](README.md).\n"
    )


def _report_dir(ctx: Context, out: Path | None) -> Path:
    return out if out is not None else Path("runs/backtest")


def _write_report(
    ctx: Context, run_rec: BacktestRunRecord, out: Path | None, name: str
) -> BacktestRunRecord:
    from sobres.data.backtest_artifacts import write_bundle

    saved = run_rec.summary.get("report_revisions", [])
    if saved and saved[-1]["holdout_trial_id"] == run_rec.holdout_trial_id:
        revision = saved[-1]
    else:
        text = _render(ctx, run_rec)
        revision = {
            "number": len(saved) + 1,
            "text": text,
            "holdout_trial_id": run_rec.holdout_trial_id,
        }
        saved = [*saved, revision]
    folder = _report_dir(ctx, out)
    if folder.name.endswith(f"--{run_rec.id}"):
        folder = folder.parent
    record = ctx.storage.backtests.strategy_by_id(run_rec.strategy_id)
    assert record is not None
    folder = folder / f"{run_rec.started_at:%Y-%m-%d}--{name}--v{record.version}--{run_rec.id}"
    path = folder / f"report-r{revision['number']:03d}.md"
    updated = replace(
        run_rec,
        report_path=str(path),
        report_sha256=sha256_text(revision["text"]),
        summary={**run_rec.summary, "report_revisions": saved, "artifact_pending": True},
    )
    # Commit canonical bytes before filesystem output. A failed write can be repaired.
    ctx.storage.backtests.update_run(updated)
    try:
        write_bundle(folder, updated, ctx.storage.backtests)
    except OSError as exc:
        raise UsageError(
            "report saved in SQLite; artifact write failed",
            hint=f"rerun sobres backtest report {run_rec.id} --out <writable-folder>",
        ) from exc
    updated = replace(updated, summary={**updated.summary, "artifact_pending": False})
    ctx.storage.backtests.update_run(updated)
    return updated


def _table(
    run_rec: BacktestRunRecord,
    result_trials: Sequence[BacktestTrialRecord],
    failing: Sequence[str],
    label: str,
) -> BacktestTable:
    rows = []
    for t in sorted(result_trials, key=lambda t: (t.split != "holdout", t.number))[:25]:
        v = t.values
        rows.append(
            {
                "split": t.split,
                "trial": t.number,
                "n": int(t.metrics.get("n_resolved", t.n_events)),
                "candidates": t.n_events,
                "state": t.state,
                **{k: x for k, x in t.params},
                "mean": v.get("mean_return"),
                "p25": v.get("p25"),
                "p50": v.get("p50"),
                "p75": v.get("p75"),
                "p95": v.get("p95"),
                "objective": v.get("objective"),
            }
        )
    table = BacktestTable(
        rows=rows,
        columns=list(rows[0]) if rows else [],
        run_id=run_rec.id,
        report_path=run_rec.report_path,
        verdict=label,
        failing=list(failing),
        summary={
            k: v
            for k, v in run_rec.summary.items()
            if k
            not in ("requests", "cache_hits", "input_snapshot", "report_revisions", "sample_rows")
        },
    )
    table.provenance.notes = [f"verdict {label}", *failing]
    return table


@register(
    "backtest.run",
    "Replay a stored strategy over history: baseline, optional search, markdown report.",
    result=BacktestTable,
    long_running=True,
    uses_providers=True,
    example="backtest run bracket-call-v1 --start 2023-10-01 --out runs/backtest",
)
def backtest_run(p: BacktestRunParams, ctx: Context) -> BacktestTable:
    record = _get_strategy(ctx, p.name, p.version)
    if record.retired_at is not None:
        raise UsageError("retired strategies cannot start new runs")
    d = _definition(record)
    kind = kind_of(d)
    if kind.name == mx.NAME and p.universe_file is None:
        raise UsageError(
            f"{d.name} needs --universe-file: the names whose calls quote within $0.05 today",
            hint="make one with: sobres options liquid-universe --out <dir>",
        )
    if kind.name in (bc.NAME, mx.NAME) and p.data_mode == "strict":
        raise UsageError(
            (
                "strict backtesting unavailable: historical index membership, "
                "cap/sector and earnings revision vintages are not supplied by the "
                "current loader"
            ),
            hint="use --data-mode retrospective for exploratory results with explicit bias flags",
        )
    optimizer = _optimizer(p, d)  # validate the search budget before provider requests
    start, end = _window(p, ctx)
    frozen_split = None
    source_run = None
    if p.replay_run:
        from sobres.data.backtest_snapshot import bracket_event

        source_run = _get_run(ctx, p.replay_run)
        if source_run.strategy_id != record.id or kind.name != bc.NAME:
            raise UsageError("replay requires the same stored bracket strategy version")
        snapshot = source_run.summary.get("input_snapshot")
        if not snapshot:
            raise UsageError(
                "run has no retained input snapshot; legacy trade rows "
                "cannot recreate quote history"
            )
        if p.start or p.end:
            raise UsageError("replay uses the source window; omit --start and --end")
        start, end = source_run.window_start, source_run.window_end
        loaded = Loaded(
            [bracket_event(row) for row in snapshot],
            source_run.universe,
            [
                *source_run.flags,
                "replay-selection-only",
                "retrospective",
                "snapshot-quote-provenance-requires-audit",
            ],
            [f"Replay of retained selection inputs: {source_run.id}"],
            sample_rows=source_run.summary.get("sample_rows", []),
            checkpoints=source_run.summary.get("checkpoints", []),
            status=source_run.status,
        )
        selected = tuple(
            e for e in loaded.events if e.event_id not in source_run.summary.get("purged", [])
        )
        frozen_split = Split(
            selected,
            (),
            source_run.selection_seasons,
            source_run.holdout_seasons,
            tuple(source_run.summary.get("purged", [])),
        )
    elif kind.name == mx.NAME:
        assert p.universe_file is not None
        loaded = load_max_itm(
            ctx,
            p,
            start,
            end,
            universe=read_universe_file(p.universe_file),
            tools={
                "Loaded": Loaded,
                "admit": _admit,
                "universe_config": _universe_config,
                # max-itm-call has no cap band (0031 MX2): the bracket defaults mean "none"
                "cap_band": (
                    None if p.cap_min == CAP_MIN else p.cap_min,
                    None if p.cap_max == CAP_MAX else p.cap_max,
                ),
                "closes": _closes,
                "options": _options,
                "listed": _listed,
                "ramp_cache": _RampCache,
                "prior_ramp": _prior_ramp,
                "rate_block": _rate_block,
                "dividend_history_days": DIVIDEND_HISTORY_DAYS,
            },
        )
    else:
        loaded = (_load_bracket if kind.name == bc.NAME else _load_equity)(ctx, p, start, end)
    if not loaded.events:
        raise InsufficientDataError("no events to test", hint="widen --start or the universe")
    fp = fingerprint(loaded.events)
    statuses = {
        o.event_id: f"{o.status}:{o.reason or ''}"
        for o in (kind.simulate(e, d.as_is()) for e in loaded.events)
    }
    loaded.sample_rows = [
        {**r, "outcome": statuses.get(r["event_id"], "not_sampled")} for r in loaded.sample_rows
    ]
    selected_rows = [r for r in loaded.sample_rows if r["selected"]]
    if selected_rows:
        resolved_mass = sum(
            r["weight"] for r in selected_rows if r["outcome"].startswith("resolved")
        )
        total_mass = sum(r["weight"] for r in selected_rows)
        if resolved_mass / total_mass < 0.9:
            loaded.flags.append("coverage_imbalance")
        loaded.notes.append(
            f"Resolved weighted frame coverage {resolved_mass / total_mass:.1%}; "
            "resolved-only means may have nonresponse bias."
        )
    parts = frozen_split or split(loaded.events, kind, p.holdout_seasons)
    result = run(
        d,
        loaded.events,
        optimizer,
        trials=1 if p.optimizer == "none" else p.trials,
        seed=p.seed,
        objective=p.objective,
        holdout_seasons=p.holdout_seasons,
        min_trades=p.min_trades,
        resamples=p.resamples,
        vary_costs=p.vary_costs,
        weights={r["event_id"]: r["weight"] for r in loaded.sample_rows if r["selected"]},
        frozen_split=frozen_split,
    )
    if loaded.status != "complete":
        for trial in result.trials:
            trial.objective = None
            trial.state = loaded.status
            trial.summary = replace(
                trial.summary,
                ci_low=None,
                ci_high=None,
                p_value=None,
                lcb10=None,
                inference_note="Stopped run: partial descriptive results only.",
            )
        result.best = None
    run_id = uuid.uuid4().hex[:12]
    best_number = None if result.best is None else result.best.number
    trial_recs, trade_recs = [], []
    for t in result.trials:
        rec = _trial_record(run_id, t, d, "selection")
        trial_recs.append(rec)
        if p.keep_trades == "all" or t.number in (0, best_number):
            trade_recs.extend(_trade_rows(rec.id, t.outcomes))
    pw = result.power
    run_rec = BacktestRunRecord(
        id=run_id,
        strategy_id=record.id,
        status=loaded.status,
        started_at=datetime.now(UTC),
        window_start=start,
        window_end=end,
        seed=p.seed,
        optimizer=result.optimizer,
        objective=p.objective,
        n_trials=len(result.trials),
        data_fingerprint=fp,
        sobres_version=__version__,
        git_sha=_git_sha(),
        selection_seasons=parts.selection_seasons,
        holdout_seasons=parts.holdout_seasons,
        universe=loaded.universe,
        flags=tuple(loaded.flags),
        summary={
            "analysis_version": 2,
            "replay_source": None if source_run is None else source_run.id,
            "data_mode": p.data_mode,
            "sample_rows": loaded.sample_rows,
            "checkpoints": loaded.checkpoints,
            "input_snapshot": [
                _jsonable(e) for e in loaded.events if kind.season(e) not in parts.holdout_seasons
            ],
            "analysis_sha256": fingerprint(
                [
                    d.spec_sha256,
                    fp,
                    p.seed,
                    p.optimizer,
                    p.trials,
                    p.objective,
                    p.resamples,
                    loaded.sample_rows,
                ]
            ),
            "requests": loaded.requests,
            "cache_hits": loaded.cache_hits,
            "notes": loaded.notes,
            "headline": loaded.headline,
            "purged": list(parts.purged),
            "resamples": p.resamples,
            "min_trades": p.min_trades,
            "best_trial": best_number,
            "power": (
                None
                if pw is None
                else {"sigma": pw.sigma, "rho": pw.rho, "m": pw.events_per_season, "n": pw.n}
            ),
            "window_args": {
                "index": p.index,
                "sectors": p.sectors,
                "market": p.market,
                "cap_min": p.cap_min,
                "cap_max": p.cap_max,
                "tickers": p.tickers,
                "sample_per_quarter": p.sample_per_quarter,
                "data_mode": p.data_mode,
                "max_requests": p.max_requests,
                "holdout_seasons": p.holdout_seasons,
                "risk_free": p.risk_free,
            },
        },
        finished_at=datetime.now(UTC),
    )
    ctx.storage.backtests.save_run(run_rec, trial_recs, trade_recs)
    run_rec = _write_report(ctx, run_rec, p.out, d.name)
    v = verdict(result, None)
    v = replace(v, failing=(*v.failing, *(f"data limitation: {f}" for f in run_rec.flags)))
    return _table(run_rec, trial_recs, v.failing, v.label)


class RunIdParams(Params):
    run: str = positional(description="Run id (see `sobres backtest runs`).")


def _get_run(ctx: Context, run_id: str) -> BacktestRunRecord:
    found = ctx.storage.backtests.get_run(run_id)
    if found is None:
        matches = [
            r
            for s in ctx.storage.backtests.list_strategies(include_retired=True)
            for r in ctx.storage.backtests.list_runs(s.id)
            if r.id.startswith(run_id)
        ]
        if len(matches) == 1:
            return matches[0]
        raise UsageError(f"no backtest run {run_id!r}", hint="list them: sobres backtest runs")
    return found


class HoldoutParams(RunIdParams):
    trial: int | None = Field(default=None, description="Trial to test. Default: the best.")
    reopen: bool = Field(
        default=False,
        description=(
            "Open the held-out seasons again. Every artifact is then stamped "
            "holdout-contaminated. Default off: they open once."
        ),
    )
    out: Path | None = Field(default=None, description="Directory for the regenerated report.")
    workers: int = Field(
        default=1,
        ge=1,
        le=1,
        description="Sequential loading preserves hard quote-budget and checkpoint order.",
    )


@register(
    "backtest.holdout",
    "Test one trial on the held-out seasons, once.",
    result=BacktestTable,
    long_running=True,
    uses_providers=True,
    example="backtest holdout 1a2b3c4d5e6f --trial 0",
)
def backtest_holdout(p: HoldoutParams, ctx: Context) -> BacktestTable:
    run_rec = _get_run(ctx, p.run)
    if run_rec.holdout_opened_at is not None and not p.reopen:
        raise UsageError(
            f"run {run_rec.id}'s held-out seasons were opened on "
            f"{run_rec.holdout_opened_at:%Y-%m-%d}",
            hint="pass --reopen to test again; the run is then stamped holdout-contaminated",
        )
    if "replay-selection-only" in run_rec.flags:
        raise UsageError("replay is selection-only; reserve the original experiment for holdout")
    if not run_rec.holdout_seasons:
        raise UsageError(f"run {run_rec.id} has no held-out seasons")
    record = ctx.storage.backtests.strategy_by_id(run_rec.strategy_id)
    assert record is not None
    d = _definition(record)
    kind = kind_of(d)
    trials = {
        t.number: t for t in ctx.storage.backtests.trials(run_rec.id) if t.split == "selection"
    }
    if p.trial is not None:
        number: int | None = p.trial
    else:
        ranked = _rebuild(ctx, run_rec)[0].best
        number = None if ranked is None else ranked.number
    if number is None or number not in trials:
        raise UsageError(f"no trial {number} in run {run_rec.id}")
    trial_id = f"{run_rec.id}:holdout:{number}:{uuid.uuid4().hex[:8]}"
    run_rec = ctx.storage.backtests.reserve_holdout(run_rec.id, trial_id, reopen=p.reopen)
    args = dict(run_rec.summary.get("window_args", {}))
    rp = BacktestRunParams(
        name=record.name,
        start=run_rec.window_start,
        end=run_rec.window_end,
        workers=1,
        monitor="off",
        seed=run_rec.seed,
        data_mode=args.pop("data_mode", "retrospective"),
        **{k: v for k, v in args.items() if v is not None},
    )
    loaded = (
        _load_bracket(ctx, rp, run_rec.window_start, run_rec.window_end, open_holdout=True)
        if kind.name == bc.NAME
        else _load_equity(ctx, rp, run_rec.window_start, run_rec.window_end)
    )
    held = [e for e in loaded.events if kind.season(e) in run_rec.holdout_seasons]
    outcomes, summary = holdout_summary(
        d,
        held,
        dict(trials[number].params),
        seed=run_rec.seed,
        resamples=int(run_rec.summary.get("resamples", 10_000)),
    )
    trial = Trial(number, d.coerce(dict(trials[number].params)), outcomes, summary, None)
    rec = replace(
        _trial_record(run_rec.id, trial, d, "holdout"),
        id=trial_id,
    )
    reopened = p.reopen
    if reopened:
        old = [t.id for t in ctx.storage.backtests.trials(run_rec.id) if t.split == "holdout"]
        del old  # earlier openings stay stored as history
    ctx.storage.backtests.add_trials([rec], _trade_rows(rec.id, outcomes))
    run_rec = replace(
        run_rec,
        holdout_opened_at=datetime.now(UTC),
        holdout_trial_id=rec.id,
        holdout_contaminated=run_rec.holdout_contaminated or reopened,
    )
    ctx.storage.backtests.update_run(run_rec)
    run_rec = _write_report(
        ctx,
        run_rec,
        p.out or (Path(run_rec.report_path).parent if run_rec.report_path else None),
        d.name,
    )
    result, _, holdout = _rebuild(ctx, run_rec)
    v = verdict(result, None if holdout is None else holdout[1])
    v = replace(v, failing=(*v.failing, *(f"data limitation: {f}" for f in run_rec.flags)))
    return _table(run_rec, ctx.storage.backtests.trials(run_rec.id), v.failing, v.label)


class SampleSizeParams(RunIdParams):
    delta: list[float] = Field(
        default_factory=lambda: [0.02, 0.05, 0.10],
        description=("Edges (mean return on debit) to size for. Default 0.02 0.05 0.10."),
    )
    alpha: float = Field(default=0.05, gt=0, lt=0.5, description="One-sided level. Default 0.05.")
    power: float = Field(default=0.80, gt=0.5, lt=1, description="Power. Default 0.80.")


@register(
    "backtest.sample_size",
    "Events needed for a given edge, from a run's baseline.",
    result=RecordsResult,
    example="backtest sample-size 1a2b3c4d5e6f --delta 0.02 0.05",
)
def backtest_sample_size(p: SampleSizeParams, ctx: Context) -> RecordsResult:
    run_rec = _get_run(ctx, p.run)
    pw = run_rec.summary.get("power")
    if not pw:
        raise InsufficientDataError(f"run {run_rec.id} has too few resolved events for sigma")
    rep = power_report(
        pw["sigma"], pw["rho"], pw["m"], int(pw["n"]), alpha=p.alpha, power=p.power, edges=p.delta
    )
    rows = [
        {
            "edge": r.delta,
            "needed_iid": r.n_iid,
            "needed": r.n_required,
            "have": rep.n,
            "enough": "yes" if rep.n >= r.n_required else "no",
        }
        for r in rep.rows
    ]
    out = RecordsResult(rows=rows, columns=list(rows[0]))
    out.provenance.notes = [
        f"sigma {rep.sigma:.4f}, rho {rep.rho:.4f}, {rep.events_per_season:.0f} events/season, "
        f"design effect {rep.design_effect:.2f}, effective n {rep.n_eff:.0f}, minimum "
        f"detectable edge {rep.mde:.4f} at alpha {rep.alpha}, power {rep.power}"
    ]
    return out


class ReportParams(RunIdParams):
    out: Path | None = Field(default=None, description="Directory. Default: the run's folder.")


@register(
    "backtest.report",
    "Regenerate a run's markdown report from the stored rows.",
    result=MessageResult,
    example="backtest report 1a2b3c4d5e6f --out runs/backtest",
)
def backtest_report(p: ReportParams, ctx: Context) -> MessageResult:
    run_rec = _get_run(ctx, p.run)
    out = p.out or (Path(run_rec.report_path).parent if run_rec.report_path else None)
    record = ctx.storage.backtests.strategy_by_id(run_rec.strategy_id)
    assert record is not None
    before = run_rec.report_sha256
    run_rec = _write_report(ctx, run_rec, out, record.name)
    same = "identical to the stored hash" if before == run_rec.report_sha256 else "changed"
    return MessageResult(message=f"wrote the report ({same})")


class RunsParams(Params):
    name: str | None = positional(default=None, description="Strategy name. Default: all.")


@register("backtest.runs", "List backtest runs.", result=RecordsResult)
def backtest_runs(p: RunsParams, ctx: Context) -> RecordsResult:
    strategies = ctx.storage.backtests.list_strategies(include_retired=True)
    if p.name is not None:
        strategies = [s for s in strategies if s.name == p.name]
    rows = []
    for s in strategies:
        for r in ctx.storage.backtests.list_runs(s.id):
            rows.append(
                {
                    "run": r.id,
                    "strategy": f"{s.name} v{s.version}",
                    "window": f"{r.window_start}..{r.window_end}",
                    "optimizer": r.optimizer,
                    "trials": r.n_trials,
                    "holdout": "opened" if r.holdout_opened_at else "closed",
                    "report_path": r.report_path,
                }
            )
    return RecordsResult(rows=rows, columns=list(rows[0]) if rows else [])


class TradesParams(RunIdParams):
    trial: int = Field(default=0, ge=0, description="Trial number. Default 0, the as-is set.")
    split: Literal["selection", "holdout"] = Field(
        default="selection", description="Default selection."
    )


@register(
    "backtest.trades",
    "Every simulated trade of one trial.",
    result=RecordsResult,
    example="backtest trades 1a2b3c4d5e6f --trial 0",
)
def backtest_trades(p: TradesParams, ctx: Context) -> RecordsResult:
    run_rec = _get_run(ctx, p.run)
    trials = [
        t
        for t in ctx.storage.backtests.trials(run_rec.id)
        if t.number == p.trial and t.split == p.split
    ]
    if not trials:
        raise UsageError(f"no {p.split} trial {p.trial} in run {run_rec.id}")
    rows = [
        {
            k: v.isoformat() if isinstance(v, date) else v
            for k, v in asdict(t).items()
            if k not in ("id", "trial_id")
        }
        for t in ctx.storage.backtests.trades(trials[-1].id)
    ]
    return RecordsResult(rows=rows, columns=list(rows[0]) if rows else [])
