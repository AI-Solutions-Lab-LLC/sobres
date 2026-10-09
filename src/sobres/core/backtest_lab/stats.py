"""Outcome statistics for a set of resolved events (0030 design 5).

* Quantiles use linear interpolation between order statistics (Hyndman and Fan 1996,
  type 7, numpy's default).
* Intervals and the p-value come from a seeded circular moving-block bootstrap over
  events in entry-date order (Politis and Romano 1992), reusing 0018's ``block_indices``,
  so clusters of events in the same weeks stay together. Block length ``n ** (1/3)``,
  at most 20.
  One-sided p for H0: mean <= 0 is ``(1 + #{m*_b - m >= m}) / (B + 1)``.
* Win rate carries a Wilson score interval (Wilson 1927):
  ``(p + z^2/2n +- z sqrt(p(1-p)/n + z^2/4n^2)) / (1 + z^2/n)``.
* Sharpe and Sortino are per season (mean over sd, mean over downside deviation), and are
  annualized by the four seasons per year, never a bare literal.
* CVaR 5% is the mean of the worst 5% of event returns (Rockafellar and Uryasev 2000).
"""

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date

import numpy as np
import numpy.typing as npt

from sobres.core.backtest_lab.trades import EventOutcome
from sobres.core.options.evaluation import block_indices

SEASONS_PER_YEAR = 4
QUANTILES = (0.05, 0.25, 0.50, 0.75, 0.95)
DEFAULT_RESAMPLES = 10_000
DEFAULT_BLOCK = 20
Z95 = 1.959963984540054


@dataclass(frozen=True)
class Summary:
    n_events: int
    n_resolved: int
    n_unresolved: int
    n_excluded: int
    n_trades: int
    mean: float | None = None
    sd: float | None = None
    quantiles: Mapping[str, float] = field(default_factory=dict)
    ci_low: float | None = None
    ci_high: float | None = None
    p_value: float | None = None
    t_stat: float | None = None
    win_rate: float | None = None
    win_low: float | None = None
    win_high: float | None = None
    mean_pnl: float | None = None
    sd_pnl: float | None = None
    total_pnl: float | None = None
    pnl_per_1000_debit: float | None = None
    profit_factor: float | None = None
    cvar05: float | None = None
    worst: float | None = None
    best: float | None = None
    season_count: int = 0
    season_mean_pnl: float | None = None
    sharpe_season: float | None = None
    sortino_season: float | None = None
    sharpe_annual: float | None = None
    max_drawdown: float | None = None
    worst_season_pnl: float | None = None
    annual_pnl_quantiles: Mapping[str, float] = field(default_factory=dict)
    lcb10: float | None = None
    by_season: Mapping[str, dict[str, float]] = field(default_factory=dict)
    exclusions: Mapping[str, int] = field(default_factory=dict)
    unresolved_full_loss_mean: float | None = None

    def as_dict(self) -> dict[str, object]:
        return {k: getattr(self, k) for k in self.__dataclass_fields__}


def quantiles(values: npt.ArrayLike, qs: Sequence[float] = QUANTILES) -> dict[str, float]:
    x = np.asarray(values, dtype=float)
    return {f"p{round(q * 100):02d}": float(np.quantile(x, q)) for q in qs}


def wilson(wins: int, n: int, z: float = Z95) -> tuple[float, float]:
    if n == 0:
        return (math.nan, math.nan)
    p = wins / n
    denom = 1 + z * z / n
    centre = p + z * z / (2 * n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return ((centre - half) / denom, (centre + half) / denom)


def block_length(n: int, cap: int = DEFAULT_BLOCK) -> int:
    """``round(n ** (1/3))`` capped at ``cap``: grows with n (Hall, Horowitz and Jing 1995)."""
    root: float = float(n) ** (1 / 3)
    return max(1, min(cap, round(root)))


def bootstrap_means(
    values: npt.ArrayLike, *, seed: int, resamples: int = DEFAULT_RESAMPLES,
    block: int = DEFAULT_BLOCK,
) -> np.ndarray:  # fmt: skip
    x = np.asarray(values, dtype=float)
    idx = block_indices(len(x), block_length(len(x), block), resamples, seed)
    return x[idx].mean(axis=1)  # type: ignore[no-any-return]


def p_value_positive(values: npt.ArrayLike, means: np.ndarray) -> float:
    m = float(np.mean(np.asarray(values, dtype=float)))
    return float((1 + np.sum(means - m >= m)) / (len(means) + 1))


def max_drawdown(pnl_path: npt.ArrayLike) -> float:
    """Largest peak-to-trough fall of cumulative P&L, in dollars (0 when it never falls).

    Dollars, not a fraction of a stake: with one contract per leg the cumulative loss can
    exceed any notional account, and a percentage of it would mean nothing.
    """
    equity = np.concatenate([[0.0], np.cumsum(np.asarray(pnl_path, dtype=float))])
    return float(np.max(np.maximum.accumulate(equity) - equity))


def summarize(
    outcomes: Sequence[EventOutcome],
    *,
    seed: int,
    resamples: int = DEFAULT_RESAMPLES,
    start_equity: float = 100_000.0,
) -> Summary:
    resolved = sorted(
        (o for o in outcomes if o.status == "resolved" and o.return_on_debit is not None),
        key=lambda o: (o.entry_date or date.min, o.event_id),
    )
    exclusions: dict[str, int] = defaultdict(int)
    for o in outcomes:
        if o.status != "resolved":
            exclusions[f"{o.status}:{o.reason}"] += 1
    counts = {
        "n_events": len(outcomes),
        "n_resolved": len(resolved),
        "n_unresolved": sum(1 for o in outcomes if o.status == "unresolved"),
        "n_excluded": sum(1 for o in outcomes if o.status == "excluded"),
        "n_trades": sum(1 for o in resolved for t in o.trades if t.status == "resolved"),
        "exclusions": dict(sorted(exclusions.items())),
    }
    if len(resolved) < 2:
        return Summary(**counts)  # type: ignore[arg-type]
    r = np.array([o.return_on_debit for o in resolved], dtype=float)
    pnl = np.array([o.net_pnl for o in resolved], dtype=float)
    debit = np.array([o.debit for o in resolved], dtype=float)
    means = bootstrap_means(r, seed=seed, resamples=resamples)
    lo, hi = np.quantile(means, [0.025, 0.975])
    wins = int(np.sum(r > 0))
    w_lo, w_hi = wilson(wins, len(r))
    gains, losses = pnl[pnl > 0].sum(), -pnl[pnl < 0].sum()
    k = max(1, math.ceil(0.05 * len(r)))
    seasons: dict[str, list[EventOutcome]] = defaultdict(list)
    for o in resolved:
        seasons[o.season].append(o)
    season_pnl = {s: float(sum(o.net_pnl or 0 for o in v)) for s, v in sorted(seasons.items())}
    season_debit = {s: float(sum(o.debit or 0 for o in v)) for s, v in sorted(seasons.items())}
    season_ret = np.array([season_pnl[s] / season_debit[s] for s in season_pnl], dtype=float)
    sharpe = sortino = annual = None
    if len(season_ret) >= 2 and season_ret.std(ddof=1) > 0:
        sharpe = float(season_ret.mean() / season_ret.std(ddof=1))
        annual = sharpe * math.sqrt(SEASONS_PER_YEAR)
        downside = season_ret[season_ret < 0]
        if len(downside):
            dd = math.sqrt(float(np.mean(np.minimum(season_ret, 0.0) ** 2)))
            sortino = float(season_ret.mean() / dd) if dd > 0 else None
    rng = np.random.default_rng(seed)
    season_values = np.array(list(season_pnl.values()), dtype=float)
    annual_draws = rng.choice(season_values, size=(resamples, SEASONS_PER_YEAR)).sum(axis=1)
    unresolved = [o for o in outcomes if o.status == "unresolved"]
    full_loss = None
    if unresolved:
        full_loss = float(np.mean(np.concatenate([r, -np.ones(len(unresolved))])))
    return Summary(
        **counts,  # type: ignore[arg-type]
        mean=float(r.mean()),
        sd=float(r.std(ddof=1)),
        quantiles=quantiles(r),
        ci_low=float(lo),
        ci_high=float(hi),
        p_value=p_value_positive(r, means),
        t_stat=float(r.mean() / (r.std(ddof=1) / math.sqrt(len(r)))) if r.std(ddof=1) else None,
        win_rate=wins / len(r),
        win_low=w_lo,
        win_high=w_hi,
        mean_pnl=float(pnl.mean()),
        sd_pnl=float(pnl.std(ddof=1)),
        total_pnl=float(pnl.sum()),
        pnl_per_1000_debit=float(1000 * pnl.sum() / debit.sum()),
        profit_factor=float(gains / losses) if losses > 0 else None,
        cvar05=float(np.sort(r)[:k].mean()),
        worst=float(r.min()),
        best=float(r.max()),
        season_count=len(season_pnl),
        season_mean_pnl=float(np.mean(season_values)),
        sharpe_season=sharpe,
        sortino_season=sortino,
        sharpe_annual=annual,
        max_drawdown=max_drawdown(pnl),
        worst_season_pnl=float(season_values.min()),
        annual_pnl_quantiles=quantiles(annual_draws),
        lcb10=float(np.quantile(means, 0.10)),
        by_season={
            s: {
                "n": float(len(seasons[s])),
                "mean_return": float(np.mean([o.return_on_debit for o in seasons[s]])),
                "pnl": season_pnl[s],
            }
            for s in season_pnl
        },
        unresolved_full_loss_mean=full_loss,
    )


def segment(outcomes: Sequence[EventOutcome], key: str) -> dict[str, dict[str, float]]:
    """Mean return and count by ``season``, ``sector`` or ``leg`` (resolved only)."""
    groups: dict[str, list[float]] = defaultdict(list)
    for o in outcomes:
        if o.status != "resolved":
            continue
        if key == "leg":
            for t in o.trades:
                if t.status == "resolved" and t.return_on_debit is not None:
                    groups[t.leg].append(t.return_on_debit)
        else:
            value = getattr(o, key) or "unknown"
            if o.return_on_debit is not None:
                groups[str(value)].append(o.return_on_debit)
    return {
        g: {"n": float(len(v)), "mean": float(np.mean(v)), "median": float(np.median(v))}
        for g, v in sorted(groups.items())
    }
