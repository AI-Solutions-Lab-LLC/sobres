"""Multiplicity and overfitting diagnostics over optimizer trials (0030 design 7).

* **Reality check** (White 2000). Every trial's returns are aligned on the same events
  (an event a trial did not trade contributes 0). ``T = max_k mean(r_k)``; each bootstrap
  draw recenters every trial on its own mean, ``T*_b = max_k mean(r_k[idx_b] - mean(r_k))``,
  and ``p = (1 + #{T*_b >= T}) / (B + 1)``. Resampling is 0018's circular moving block.
* **Deflated Sharpe ratio** (Bailey and Lopez de Prado 2014). With ``N`` trials whose
  Sharpe ratios have variance ``V``, the expected maximum under no skill is
  ``SR0 = sqrt(V) * ((1 - g) Phi^-1(1 - 1/N) + g Phi^-1(1 - 1/(N e)))`` with ``g`` the
  Euler-Mascheroni constant, and
  ``DSR = Phi((SR - SR0) sqrt(T - 1) / sqrt(1 - skew SR + (kurt - 1) / 4 SR^2))``, where
  ``kurt`` is the (non-excess) kurtosis of the chosen trial's returns. Known answer from
  the paper: SR 2.5 annual over 1,250 days (0.1581 daily), N = 100, V = 0.5 annual
  (0.002 daily), skew -3, kurt 10 gives SR0 = 0.1132 and DSR = 0.9004.
* **Probability of backtest overfitting** (Bailey, Borwein, Lopez de Prado and Zhu 2017),
  CSCV: split the performance matrix (rows = season blocks, columns = trials) into every
  half/half combination of blocks; in each, take the in-sample best trial and its
  out-of-sample relative rank ``w``; PBO is the share of combinations with
  ``logit(w) <= 0``.
"""

from __future__ import annotations

import itertools
import math
import warnings
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

import numpy as np
from scipy.stats import kurtosis, norm, skew

from sobres.core.backtest_lab.stats import block_length
from sobres.core.options.evaluation import block_indices

EULER = 0.5772156649015329
MAX_CSCV_COMBINATIONS = 5_000


@dataclass(frozen=True)
class OverfitReport:
    trials: int
    reality_check_p: float | None
    dsr: float | None
    sr_best: float | None
    sr0: float | None
    pbo: float | None
    cscv_combinations: int


def reality_check(
    matrix: np.ndarray, *, seed: int, resamples: int = 2_000, block: int = 20
) -> float:
    """``matrix``: events x trials of returns, events in time order."""
    n = matrix.shape[0]
    means = matrix.mean(axis=0)
    t_stat = float(means.max())
    centered = matrix - means[None, :]
    idx = block_indices(n, block_length(n, block), resamples, seed)
    draws = centered[idx].mean(axis=1).max(axis=1)
    return float((1 + np.sum(draws >= t_stat)) / (resamples + 1))


def expected_max_sharpe(n_trials: int, variance: float) -> float:
    if n_trials < 2:
        return 0.0
    a = norm.ppf(1 - 1 / n_trials)
    b = norm.ppf(1 - 1 / (n_trials * math.e))
    return float(math.sqrt(variance) * ((1 - EULER) * a + EULER * b))


def deflated_sharpe(
    sr: float, sr0: float, observations: int, skewness: float, kurt: float
) -> float:
    """DSR as a probability. ``kurt`` is non-excess kurtosis (normal = 3)."""
    denom = 1 - skewness * sr + (kurt - 1) / 4 * sr * sr
    if observations < 2 or denom <= 0:
        return math.nan
    return float(norm.cdf((sr - sr0) * math.sqrt(observations - 1) / math.sqrt(denom)))


def pbo(blocks: np.ndarray) -> tuple[float, int]:
    """``blocks``: season blocks x trials of mean performance. Returns (PBO, combinations)."""
    s, n = blocks.shape
    if s < 2 or n < 2:
        return math.nan, 0
    half = s // 2
    combos = list(itertools.combinations(range(s), half))
    if len(combos) > MAX_CSCV_COMBINATIONS:
        combos = combos[:MAX_CSCV_COMBINATIONS]
    logits = []
    for ins in combos:
        outs = [i for i in range(s) if i not in ins]
        with warnings.catch_warnings():  # an all-NaN column (a trial with no trades there)
            warnings.simplefilter("ignore", RuntimeWarning)
            is_perf = np.nanmean(blocks[list(ins)], axis=0)
            oos_perf = np.nanmean(blocks[outs], axis=0)
        if np.all(np.isnan(is_perf)):
            continue
        best = int(np.nanargmax(is_perf))
        oos = np.nan_to_num(oos_perf, nan=-np.inf)
        rank = float(np.sum(oos <= oos[best]))  # 1..n, ties count as below
        w = rank / (n + 1)
        logits.append(math.log(w / (1 - w)))
    if not logits:
        return math.nan, 0
    return float(np.mean(np.array(logits) <= 0)), len(logits)


def overfit_report(
    trial_returns: Mapping[str, Mapping[str, float]],
    event_order: Sequence[str],
    event_season: Mapping[str, str],
    best_trial: str,
    *,
    seed: int,
    resamples: int = 2_000,
) -> OverfitReport:
    """``trial_returns[trial][event]``: return on debit of each resolved event of a trial."""
    trials = list(trial_returns)
    if len(trials) < 2 or not event_order:
        return OverfitReport(len(trials), None, None, None, None, None, 0)
    m = np.zeros((len(event_order), len(trials)))
    for j, t in enumerate(trials):
        col = trial_returns[t]
        for i, e in enumerate(event_order):
            m[i, j] = col.get(e, 0.0)
    rc = reality_check(m, seed=seed, resamples=resamples)
    sharpes = np.array([
        float(np.mean(v)) / float(np.std(v, ddof=1)) if len(v) > 2 and np.std(v, ddof=1) > 0
        else np.nan
        for v in (list(trial_returns[t].values()) for t in trials)
    ])  # fmt: skip
    best = list(trial_returns[best_trial].values())
    sr_best = sr0 = dsr = None
    if len(best) > 2 and np.std(best, ddof=1) > 0 and np.sum(~np.isnan(sharpes)) >= 2:
        sr_best = float(np.mean(best) / np.std(best, ddof=1))
        sr0 = expected_max_sharpe(len(trials), float(np.nanvar(sharpes, ddof=1)))
        dsr = deflated_sharpe(
            sr_best, sr0, len(best), float(skew(best)), float(kurtosis(best, fisher=False))
        )
    seasons = sorted({event_season[e] for e in event_order})
    blocks = np.full((len(seasons), len(trials)), np.nan)
    for si, s in enumerate(seasons):
        for j, t in enumerate(trials):
            vals = [r for e, r in trial_returns[t].items() if event_season.get(e) == s]
            if vals:
                blocks[si, j] = float(np.mean(vals))
    p, combos = pbo(blocks)
    return OverfitReport(len(trials), rc, dsr, sr_best, sr0, None if math.isnan(p) else p, combos)
