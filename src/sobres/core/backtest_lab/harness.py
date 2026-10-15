"""The run: split, search, summarize, diagnose (0030 design 4-8).

Seasons are earnings seasons (the release date's calendar quarter, 0018 ``season_of``).
The last ``holdout_seasons`` are held out: the optimizer never sees them. Selection events
whose holding window comes within ``embargo_days`` of the first held-out event are purged
(Lopez de Prado 2018, ch. 7), so no selection trade overlaps a held-out one.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from typing import Any

import numpy as np

from sobres.core.backtest_lab import bracket_call, buy_and_hold, max_itm_call
from sobres.core.backtest_lab.optimize import Optimizer
from sobres.core.backtest_lab.overfit import OverfitReport
from sobres.core.backtest_lab.params import (
    Params,
    ParamSpec,
    StrategyDefinition,
    Value,
    params_key,
)
from sobres.core.backtest_lab.power import PowerReport, icc, power_report
from sobres.core.backtest_lab.stats import Summary, bootstrap_means, summarize
from sobres.core.backtest_lab.trades import EventOutcome
from sobres.core.errors import UsageError
from sobres.core.options.evaluation import MIN_EMBARGO_DAYS


@dataclass(frozen=True)
class Kind:
    name: str
    instrument: str
    params: tuple[ParamSpec, ...]
    simulate: Callable[[Any, Params], EventOutcome]
    span: Callable[[Any], tuple[date, date]]
    season: Callable[[Any], str]
    event_id: Callable[[Any], str]
    honest: tuple[tuple[str, Value], ...] = ()
    """Cost parameters a trial must keep at these values to be ranked best (design 4)."""


def rankable(trial: Trial, kind: Kind) -> bool:
    return all(str(trial.params.get(k, v)) == str(v) for k, v in kind.honest)


def best_trial(trials: Sequence[Trial], kind: Kind) -> Trial | None:
    """Highest objective among trials at the honest cost values; ties go to the earlier one."""
    scored = [t for t in trials if t.objective is not None and rankable(t, kind)]
    return max(scored, key=lambda t: (t.objective, -t.number)) if scored else None


KINDS: dict[str, Kind] = {
    bracket_call.NAME: Kind(
        bracket_call.NAME,
        "option",
        bracket_call.PARAMS,
        bracket_call.simulate,
        lambda e: (e.sessions[0], e.sessions[-1]),
        lambda e: e.season,
        lambda e: e.event_id,
        (("fill", "ask_bid"), ("dividend_policy", "exclude")),
    ),
    max_itm_call.NAME: Kind(
        max_itm_call.NAME,
        "option",
        max_itm_call.PARAMS,
        max_itm_call.simulate,
        lambda e: (e.sessions[0], e.sessions[-1]),
        lambda e: e.season,
        lambda e: e.event_id,
        (("fill", "half_spread"),),
    ),
    buy_and_hold.NAME: Kind(
        buy_and_hold.NAME,
        "equity",
        buy_and_hold.PARAMS,
        buy_and_hold.simulate,
        lambda e: (e.sessions[0], e.sessions[-1]),
        lambda e: e.season,
        lambda e: e.event_id,
    ),
}


def kind_of(definition: StrategyDefinition) -> Kind:
    kind = KINDS.get(definition.kind)
    if kind is None:
        raise UsageError(
            f"strategy kind {definition.kind!r} is not built in",
            hint=f"use one of: {', '.join(sorted(KINDS))}",
        )
    declared = {p.name for p in kind.params}
    given = {p.name for p in definition.params}
    if given != declared:
        missing, extra = sorted(declared - given), sorted(given - declared)
        raise UsageError(
            f"strategy file parameters do not match kind {kind.name}: "
            f"missing {missing or 'none'}, unknown {extra or 'none'}"
        )
    if definition.instrument != kind.instrument:
        raise UsageError(f"kind {kind.name} trades {kind.instrument}, not {definition.instrument}")
    return kind


@dataclass(frozen=True)
class Split:
    selection: tuple[Any, ...]
    holdout: tuple[Any, ...]
    selection_seasons: tuple[str, ...]
    holdout_seasons: tuple[str, ...]
    purged: tuple[str, ...]


def split(
    events: Sequence[Any], kind: Kind, holdout_seasons: int, embargo_days: int = MIN_EMBARGO_DAYS
) -> Split:
    seasons = sorted({kind.season(e) for e in events})
    if holdout_seasons < 0 or (holdout_seasons >= len(seasons) and holdout_seasons > 0):
        raise UsageError(
            f"{len(seasons)} season(s) loaded; cannot hold out {holdout_seasons}",
            hint="widen the window or lower --holdout-seasons",
        )
    held = tuple(seasons[len(seasons) - holdout_seasons :]) if holdout_seasons else ()
    holdout = tuple(e for e in events if kind.season(e) in held)
    first = min((kind.span(e)[0] for e in holdout), default=None)
    selection, purged = [], []
    for e in events:
        if kind.season(e) in held:
            continue
        if first is not None and kind.span(e)[1] + timedelta(days=embargo_days) >= first:
            purged.append(kind.event_id(e))
            continue
        selection.append(e)
    return Split(
        tuple(selection), holdout, tuple(s for s in seasons if s not in held), held, tuple(purged)
    )


@dataclass
class Trial:
    number: int
    params: Params
    outcomes: list[EventOutcome]
    summary: Summary
    objective: float | None
    state: str = "complete"


def objective_of(summary: Summary, name: str, min_trades: int) -> float | None:
    if summary.n_resolved < min_trades or summary.n_unresolved or summary.season_count < 10:
        return None
    value = {
        "mean_return_lcb": summary.lcb10,
        "mean_return": summary.mean,
        "sharpe": summary.sharpe_season,
        "expected_pnl": summary.mean_pnl,
    }[name]
    return None if value is None or math.isnan(value) else float(value)


@dataclass
class RunResult:
    definition: StrategyDefinition
    split: Split
    trials: list[Trial]
    best: Trial | None
    baseline: Trial
    power: PowerReport | None
    overfit: OverfitReport | None
    seed: int
    objective: str
    optimizer: str
    notes: list[str] = field(default_factory=list)


def evaluate(
    kind: Kind,
    events: Sequence[Any],
    params: Params,
    *,
    seed: int,
    resamples: int,
    number: int,
    objective: str,
    min_trades: int,
    weights: Mapping[str, float] | None = None,
) -> Trial:
    outcomes = [kind.simulate(e, params) for e in events]
    summary = summarize(outcomes, seed=seed, resamples=resamples, weights=weights)
    obj = objective_of(summary, objective, min_trades)
    state = "complete" if obj is not None else "too_few_trades"
    return Trial(number, dict(params), outcomes, summary, obj, state)


def pilot_power(outcomes: Sequence[EventOutcome], **kw: Any) -> PowerReport | None:
    resolved = [o for o in outcomes if o.status == "resolved" and o.return_on_debit is not None]
    if len(resolved) < 3:
        return None
    r = np.array([o.return_on_debit for o in resolved], dtype=float)
    groups: dict[str, list[float]] = {}
    for o in resolved:
        groups.setdefault(o.season, []).append(float(o.return_on_debit or 0.0))
    m = sum(len(g) ** 2 for g in groups.values()) / len(resolved)
    return power_report(float(r.std(ddof=1)), icc(groups), m, len(resolved), **kw)


def run(
    definition: StrategyDefinition,
    events: Sequence[Any],
    optimizer: Optimizer,
    *,
    trials: int,
    seed: int,
    objective: str = "mean_return_lcb",
    holdout_seasons: int = 2,
    min_trades: int = 200,
    resamples: int = 10_000,
    progress: Callable[[float, str], None] | None = None,
    vary_costs: bool = False,
    weights: Mapping[str, float] | None = None,
    frozen_split: Split | None = None,
) -> RunResult:
    kind = kind_of(definition)
    parts = frozen_split or split(events, kind, holdout_seasons)
    if not parts.selection:
        raise UsageError("no selection events left after the hold-out split")
    done: list[Trial] = []
    seen: set[str] = set()
    for number in range(trials):
        proposed = optimizer.ask()
        if proposed is None:
            break
        if not vary_costs:
            proposed = {**proposed, **dict(kind.honest)}
        params = definition.coerce(proposed)
        key = params_key(params)
        if key in seen:
            optimizer.tell(proposed, None)
            prior = next(t for t in done if params_key(t.params) == key)
            done.append(replace(prior, number=number, objective=None, state="duplicate"))
            continue
        seen.add(key)
        trial = evaluate(
            kind,
            parts.selection,
            params,
            seed=seed,
            resamples=resamples,
            number=number,
            objective=objective,
            min_trades=min_trades,
            weights=weights,
        )
        optimizer.tell(proposed, trial.objective)
        done.append(trial)
        if progress is not None:
            progress((number + 1) / trials, f"trial {len(done) - 1}")
    baseline = done[0]
    for name, honest in kind.honest:
        if name != "fill":
            continue
        # the as-is strategy at every other cost assumption: what the spread costs
        for value in definition.spec(name).grid():
            if str(value) == str(honest):
                continue
            params = definition.coerce({**baseline.params, name: value})
            if params_key(params) in seen:
                continue
            seen.add(params_key(params))
            trial = evaluate(
                kind,
                parts.selection,
                params,
                seed=seed,
                resamples=resamples,
                number=len(done),
                objective=objective,
                min_trades=min_trades,
                weights=weights,
            )
            trial.state = "cost_sensitivity"
            done.append(trial)
    best = best_trial(done, kind)
    power = pilot_power(baseline.outcomes)
    overfit = None
    # Event rows are not aligned portfolio returns. Do not zero-fill missing trades
    # and attach a misleading RC/DSR/PBO value to this event-debit estimand.
    return RunResult(
        definition, parts, done, best, baseline, power, overfit, seed, objective, optimizer.name
    )


@dataclass(frozen=True)
class Verdict:
    label: str
    failing: tuple[str, ...]


def verdict(result: RunResult, holdout: Summary | None, delta: float = 0.05) -> Verdict:
    """``research/inconclusive`` until every condition of design 7 holds."""
    failing: list[str] = ["portfolio-level multiplicity and independent confirmation unavailable"]
    if holdout is None:
        failing.append("held-out seasons not opened")
    elif holdout.mean is None or holdout.ci_low is None or holdout.ci_low <= 0:
        failing.append("held-out mean's 95% lower bound is not above zero")
    of = result.overfit
    if of is None or of.reality_check_p is None or of.reality_check_p >= 0.05:
        failing.append("reality-check p is not below 0.05")
    if of is None or of.dsr is None or not of.dsr > 0.95:
        failing.append("deflated Sharpe is not above 0.95")
    if of is None or of.pbo is None or of.pbo >= 0.5:
        failing.append("probability of backtest overfitting is not below 0.5")
    if result.power is None or result.power.underpowered(delta):
        failing.append(f"underpowered: fewer resolved events than needed for a {delta:.0%} edge")
    return Verdict("research/inconclusive" if failing else "research/supported", tuple(failing))


def holdout_summary(
    definition: StrategyDefinition,
    events: Sequence[Any],
    params: Params,
    *,
    seed: int,
    resamples: int = 10_000,
) -> tuple[list[EventOutcome], Summary]:
    kind = kind_of(definition)
    outcomes = [kind.simulate(e, definition.coerce(params)) for e in events]
    return outcomes, summarize(outcomes, seed=seed, resamples=resamples)


def mean_lcb(values: Sequence[float], seed: int) -> float:
    return float(np.quantile(bootstrap_means(values, seed=seed), 0.10))


def by_key(outcomes: Sequence[EventOutcome]) -> Mapping[str, EventOutcome]:
    return {o.event_id: o for o in outcomes}
