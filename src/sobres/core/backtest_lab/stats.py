"""Survey-weighted event descriptions and exploratory whole-quarter inference.

Summaries resample adjacent complete quarters (circular moving blocks of length two),
retaining within-quarter dependence. Fewer than ten resolved quarters have no interval,
p-value or lower-bound objective. The statistic is the weighted event-return ratio,
not a portfolio return. Quantiles use type 7 for equal weights and the inverse weighted
empirical CDF otherwise; CVaR uses exactly the worst 5% weight mass. Wilson intervals
are explicitly unweighted iid descriptions. Portfolio metrics require a funded daily
path and are left unavailable here. Legacy array-only helpers are not used for inference.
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
    unweighted_mean: float | None = None
    weight_effective_n: float | None = None
    inference_note: str = "Exploratory whole-quarter bootstrap; not an optional-stopping test."
    portfolio_note: str = "Portfolio risk metrics unavailable without a funded daily equity path."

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


def weighted_quantiles(values: np.ndarray, weights: np.ndarray) -> dict[str, float]:
    """Inverse weighted empirical CDF; census/equal weights retain type-7 quantiles."""
    if np.allclose(weights, weights[0]):
        return quantiles(values)
    order = np.argsort(values, kind="stable")
    x, w = values[order], weights[order]
    cdf = np.cumsum(w) / w.sum()
    return {
        f"p{round(q * 100):02d}": float(x[min(int(np.searchsorted(cdf, q)), len(x) - 1)])
        for q in QUANTILES
    }


def weighted_cvar(values: np.ndarray, weights: np.ndarray, mass: float = 0.05) -> float:
    """Worst 5% probability mass, including a fractional boundary observation."""
    order = np.argsort(values, kind="stable")
    x, w = values[order], weights[order]
    before = np.cumsum(w) - w
    used = np.minimum(w, np.maximum(0, mass * w.sum() - before))
    return float(np.dot(x, used) / used.sum())


def quarter_bootstrap(
    values: np.ndarray,
    weights: np.ndarray,
    seasons: Sequence[str],
    *,
    seed: int,
    resamples: int,
    block: int = 2,
) -> np.ndarray:
    """Resample adjacent whole quarters with all sampled candidates together.

    Identical seed and quarter axis give identical draws across parameter sets. Empty
    (excluded) quarters remain in the axis; zero-denominator draws are undefined.
    """
    groups = sorted(set(seasons))
    sums = np.array(
        [
            sum(v * w for v, w, s in zip(values, weights, seasons, strict=True) if s == g)
            for g in groups
        ]
    )
    mass = np.array(
        [sum(w for w, s in zip(weights, seasons, strict=True) if s == g) for g in groups]
    )
    idx = block_indices(len(groups), min(block, len(groups)), resamples, seed)
    denominator = mass[idx].sum(axis=1)
    return np.asarray(
        np.divide(
            sums[idx].sum(axis=1),
            denominator,
            out=np.full(resamples, np.nan),
            where=denominator > 0,
        )
    )


def summarize(
    outcomes: Sequence[EventOutcome],
    *,
    seed: int,
    resamples: int = DEFAULT_RESAMPLES,
    start_equity: float = 100_000.0,
    weights: Mapping[str, float] | None = None,
) -> Summary:
    del start_equity  # event-debit returns do not define a funded portfolio
    resolved = sorted(
        (o for o in outcomes if o.status == "resolved" and o.return_on_debit is not None),
        key=lambda o: (o.entry_date or date.min, o.event_id),
    )
    exclusions: dict[str, int] = defaultdict(int)
    for o in outcomes:
        if o.status != "resolved":
            exclusions[f"{o.status}:{o.reason}"] += 1
    counts = dict(
        n_events=len(outcomes),
        n_resolved=len(resolved),
        n_unresolved=sum(o.status == "unresolved" for o in outcomes),
        n_excluded=sum(o.status == "excluded" for o in outcomes),
        n_trades=sum(t.status == "resolved" for o in resolved for t in o.trades),
        exclusions=dict(sorted(exclusions.items())),
    )
    if not resolved:
        return Summary(**counts)  # type: ignore[arg-type]
    weights = weights or {}
    r = np.array([o.return_on_debit for o in resolved], dtype=float)
    pnl = np.array([o.net_pnl for o in resolved], dtype=float)
    debit = np.array([o.debit for o in resolved], dtype=float)
    w = np.array([weights.get(o.event_id, 1.0) for o in resolved])
    if not np.all(np.isfinite(w) & (w > 0)):
        raise ValueError("survey weights must be finite and positive")
    mean = float(np.average(r, weights=w))
    neff = float(w.sum() ** 2 / np.dot(w, w))
    variance_denom = w.sum() - np.dot(w, w) / w.sum()
    sd = (
        math.sqrt(float(np.dot(w, (r - mean) ** 2) / variance_denom))
        if variance_denom > 0
        else None
    )
    seasons = sorted({o.season for o in outcomes})
    groups = {s: [o for o in resolved if o.season == s] for s in seasons}
    nonempty = sum(bool(v) for v in groups.values())
    lo = hi = lcb = pvalue = None
    if nonempty >= 10:
        # Exclusions retain the common quarter axis with zero analysis mass.
        rr = np.array([o.return_on_debit or 0.0 for o in outcomes])
        ww = np.array(
            [weights.get(o.event_id, 1.0) if o.status == "resolved" else 0.0 for o in outcomes]
        )
        means = quarter_bootstrap(
            rr, ww, [o.season for o in outcomes], seed=seed, resamples=resamples
        )
        if np.all(np.isfinite(means)):
            lo, hi, lcb = (float(x) for x in np.quantile(means, [0.025, 0.975, 0.10]))
            pvalue = float((1 + np.sum(means - mean >= mean)) / (len(means) + 1))
    wins = int(np.sum(r > 0))
    wlo, whi = wilson(wins, len(r))
    gains, losses = float(np.dot(w, np.maximum(pnl, 0))), float(np.dot(w, -np.minimum(pnl, 0)))
    by_season = {
        s: {
            "n": float(len(v)),
            "mean_return": float(
                np.average(
                    [o.return_on_debit for o in v],
                    weights=[weights.get(o.event_id, 1.0) for o in v],
                )
            ),
            "pnl": float(sum(o.net_pnl or 0 for o in v)),
        }
        for s, v in groups.items()
        if v
    }
    # Preserve realized legs and charge only the funded unresolved legs their debit.
    bounds = [(float(o.return_on_debit or 0.0), weights.get(o.event_id, 1.0)) for o in resolved]
    for o in outcomes:
        if o.status != "unresolved":
            continue
        funded = [t for t in o.trades if t.debit is not None and t.entry_price is not None]
        total_debit = sum(t.debit or 0 for t in funded)
        if total_debit:
            loss_pnl = sum(t.net_pnl if t.net_pnl is not None else -(t.debit or 0) for t in funded)
            bounds.append((loss_pnl / total_debit, weights.get(o.event_id, 1.0)))
    full_loss = (
        float(np.average([x for x, _ in bounds], weights=[x for _, x in bounds]))
        if len(bounds) > len(resolved)
        else None
    )
    return Summary(
        **counts,  # type: ignore[arg-type]
        mean=mean,
        sd=sd,
        quantiles=weighted_quantiles(r, w),
        ci_low=lo,
        ci_high=hi,
        p_value=pvalue,
        lcb10=lcb,
        win_rate=wins / len(r),
        win_low=wlo,
        win_high=whi,
        mean_pnl=float(np.average(pnl, weights=w)),
        sd_pnl=float(pnl.std(ddof=1)) if len(pnl) > 1 else None,
        total_pnl=float(pnl.sum()),
        pnl_per_1000_debit=float(1000 * np.dot(w, pnl) / np.dot(w, debit)),
        profit_factor=gains / losses if losses > 0 else None,
        cvar05=weighted_cvar(r, w),
        worst=float(r.min()),
        best=float(r.max()),
        season_count=nonempty,
        by_season=by_season,
        unresolved_full_loss_mean=full_loss,
        unweighted_mean=float(r.mean()),
        weight_effective_n=neff,
        inference_note=(
            "Exploratory whole-quarter circular bootstrap, block=2; weighted ratio estimator."
            if nonempty >= 10
            else "Unavailable: fewer than ten resolved quarters."
        ),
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
