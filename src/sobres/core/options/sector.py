"""Diversifier-sector report on rolling beta to a technology proxy (0018 B5).

Each sector ETF's beta and correlation to the proxy come from ``core.risk.beta`` and
Pearson correlation over the last ``window`` aligned sessions. Sectors rank by beta,
lowest first. The word "hedge" is reserved for a measured beta below zero over the
window; every other sector is a "diversifier" (design 2.9, spec EO16).

Pure math over injected return series. No I/O, no logging.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal

import numpy as np
import pandas as pd

from sobres.core.errors import AlignmentError, UsageError
from sobres.core.risk import MIN_BETA_OVERLAP, beta

DEFAULT_WINDOW = 252

Label = Literal["hedge", "diversifier"]


@dataclass(frozen=True)
class SectorRow:
    """One sector's measured relation to the proxy over its window."""

    sector: str
    beta: float
    correlation: float
    n_obs: int
    label: Label


@dataclass(frozen=True)
class SectorReport:
    proxy: str
    window: int
    rows: tuple[SectorRow, ...]  # ranked by beta, lowest first
    insufficient: tuple[tuple[str, int], ...]  # (sector, observations) below the minimum
    any_negative: bool
    statement: str
    suggested: str | None  # the value to pass as --diversifier-sector; a suggestion only


def hedge_sector_report(
    sector_returns: Mapping[str, pd.Series],
    proxy_returns: pd.Series,
    *,
    proxy: str = "XLK",
    window: int = DEFAULT_WINDOW,
) -> SectorReport:
    """Rank sectors by ``beta = cov(s, p) / var(p)`` over the last ``window`` sessions.

    The window is the trailing ``window`` observations of the sector/proxy overlap.
    A sector with fewer than ``MIN_BETA_OVERLAP`` overlapping observations is listed
    as insufficient, never given a beta. A sector is labelled ``hedge`` only when its
    beta is strictly negative; otherwise ``diversifier``. The statement says outright
    whether any beta was negative, so an all-positive window cannot read as a hedge.
    """
    if window < MIN_BETA_OVERLAP:
        raise UsageError(f"window must be at least {MIN_BETA_OVERLAP} sessions")
    rows: list[SectorRow] = []
    insufficient: list[tuple[str, int]] = []
    for name, series in sector_returns.items():
        both = pd.concat([series.rename("s"), proxy_returns.rename("p")], axis=1, join="inner")
        both = both.tail(window)
        try:
            b = beta(both["s"], both["p"])
        except AlignmentError:
            insufficient.append((name, len(both)))
            continue
        corr = float(np.corrcoef(both["s"].to_numpy(), both["p"].to_numpy())[0, 1])
        rows.append(SectorRow(name, b, corr, len(both), "hedge" if b < 0 else "diversifier"))
    ranked = tuple(sorted(rows, key=lambda r: (r.beta, r.sector)))
    negatives = [r.sector for r in ranked if r.beta < 0]
    if negatives:
        statement = (
            f"{len(negatives)} of {len(ranked)} sectors had a negative beta to {proxy} over "
            f"the last {window} sessions: {', '.join(negatives)}."
        )
    else:
        statement = (
            f"No sector had a negative beta to {proxy} over the last {window} sessions; "
            "every sector is a diversifier, not a hedge."
        )
    return SectorReport(
        proxy,
        window,
        ranked,
        tuple(insufficient),
        bool(negatives),
        statement,
        ranked[0].sector if ranked else None,
    )
