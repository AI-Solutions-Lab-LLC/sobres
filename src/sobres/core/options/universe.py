"""Universe by market cap, sector and study window (0018 EO13, OD13).

Bands and sectors are parameters of the frozen strategy, not constants of the
math. A cap or sector taken from today's data carries its flag into the result.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date

from sobres.core.options.models import UniverseMember

STUDY_START = date(2025, 1, 20)
CAP_MIN = 5e9
CAP_MAX = 200e9
GICS_SECTOR_NAMES: tuple[str, ...] = (
    "Communication Services",
    "Consumer Discretionary",
    "Consumer Staples",
    "Energy",
    "Financials",
    "Health Care",
    "Industrials",
    "Information Technology",
    "Materials",
    "Real Estate",
    "Utilities",
)
"""The eleven GICS sectors. Every one is admitted by default (0030): no sector is required."""
DEFAULT_SECTORS = GICS_SECTOR_NAMES
CEILING_REPORT = (200e9, 500e9, None)


@dataclass(frozen=True)
class UniverseConfig:
    cap_min: float | None = CAP_MIN
    """Smallest market cap admitted; None applies no floor (0031's default)."""
    cap_max: float | None = CAP_MAX
    sectors: tuple[str, ...] = DEFAULT_SECTORS
    study_start: date = STUDY_START
    us_only: bool = True
    """Admit only names whose primary listing is a US exchange (0026)."""


@dataclass(frozen=True)
class UniverseResult:
    included: tuple[str, ...]
    excluded: Mapping[str, str]
    flags: frozenset[str] = field(default_factory=frozenset)
    flagged_names: Mapping[str, tuple[str, ...]] = field(default_factory=dict)

    @property
    def coverage(self) -> dict[str, int]:
        counts: dict[str, int] = {"included": len(self.included)}
        for reason in self.excluded.values():
            counts[reason] = counts.get(reason, 0) + 1
        return counts


def exclusion_reason(member: UniverseMember, config: UniverseConfig) -> str | None:
    """The first gate the name fails: listing, then sector, then cap; ``None`` when admitted."""
    if config.us_only:
        if member.us_listed is None:
            return "listing_unknown"
        if not member.us_listed:
            return "not_us_listed"
    if member.sector not in config.sectors:
        return "sector_excluded"
    if config.cap_min is not None and member.market_cap < config.cap_min:
        return "cap_below_band"
    if config.cap_max is not None and member.market_cap > config.cap_max:
        return "cap_above_band"
    return None


def resolve_universe(members: Iterable[UniverseMember], config: UniverseConfig) -> UniverseResult:
    """Apply the band and sector; flag any run that used as-of-today inputs."""
    included: list[str] = []
    excluded: dict[str, str] = {}
    flagged: dict[str, list[str]] = {}
    for m in members:
        reason = exclusion_reason(m, config)
        if reason:
            excluded[m.security_id] = reason
        else:
            included.append(m.security_id)
        if m.cap_as_of == "today":
            flagged.setdefault("cap-as-of-today", []).append(m.security_id)
        if m.sector_as_of == "today":
            flagged.setdefault("sector-as-of-today", []).append(m.security_id)
    return UniverseResult(
        tuple(included),
        excluded,
        frozenset(flagged),
        {k: tuple(v) for k, v in flagged.items()},
    )


def in_study_window(event_date: date, config: UniverseConfig) -> bool:
    """Prior events before the study start are out of the window."""
    return event_date >= config.study_start


def band_counts(
    members: Sequence[UniverseMember],
    config: UniverseConfig,
    ceilings: Sequence[float | None] = CEILING_REPORT,
) -> dict[str, int]:
    """Eligible names at each cap ceiling, so owners can see how a ceiling changes the list."""
    out: dict[str, int] = {}
    for ceiling in ceilings:
        trial = replace(config, cap_max=ceiling)
        label = "no_ceiling" if ceiling is None else f"{ceiling / 1e9:g}B"
        out[label] = sum(exclusion_reason(m, trial) is None for m in members)
    return out


def compare_sources(
    primary: Iterable[UniverseMember],
    alternate: Iterable[UniverseMember],
    config: UniverseConfig,
) -> list[str]:
    """Names whose eligibility differs between two sources (OD13 coverage report)."""
    other = {m.security_id: m for m in alternate}
    differing: list[str] = []
    for m in primary:
        twin = other.get(m.security_id)
        if twin is None:
            continue
        if exclusion_reason(m, config) != exclusion_reason(twin, config):
            differing.append(m.security_id)
    return sorted(differing)
