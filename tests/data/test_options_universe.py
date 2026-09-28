"""Universe band, sector, study window and as-of-today flags.

Scenarios: EO13 Universe by market cap, sector and study window; OD13
Point-in-time market cap and sector
"""

from __future__ import annotations

from datetime import date

from sobres.core.options import universe as uni
from sobres.core.options.models import UniverseMember

CFG = uni.UniverseConfig()
TECH = "Information Technology"


def _m(sid: str, cap_b: float, sector: str = TECH, **kw: str) -> UniverseMember:
    return UniverseMember(sid, sector, cap_b * 1e9, **kw)  # type: ignore[arg-type]


def test_eo13_band_sector_and_reasons() -> None:
    """Scenario: EO13 Universe by market cap, sector and study window."""
    result = uni.resolve_universe(
        [
            _m("IN", 50),
            _m("SMALL", 4.9),
            _m("BIG", 200.1),
            _m("EDGE_LO", 5),
            _m("EDGE_HI", 200),
            _m("ENERGY", 50, "Energy"),
        ],
        CFG,
    )
    assert result.included == ("IN", "EDGE_LO", "EDGE_HI")
    assert result.excluded == {
        "SMALL": "cap_below_band",
        "BIG": "cap_above_band",
        "ENERGY": "sector_excluded",
    }
    assert result.coverage == {
        "included": 3,
        "cap_below_band": 1,
        "cap_above_band": 1,
        "sector_excluded": 1,
    }


def test_eo13_study_window_starts_20_january_2025() -> None:
    """Scenario: EO13 Universe by market cap, sector and study window."""
    assert not uni.in_study_window(date(2025, 1, 19), CFG)
    assert uni.in_study_window(date(2025, 1, 20), CFG)


def test_recorded_diversifier_sector_is_admitted() -> None:
    cfg = uni.UniverseConfig(sectors=(TECH, "Health Care"))
    assert uni.resolve_universe([_m("HC", 50, "Health Care")], cfg).included == ("HC",)


def test_od13_as_of_today_inputs_are_flagged_with_names() -> None:
    """Scenario: OD13 Point-in-time market cap and sector."""
    result = uni.resolve_universe(
        [_m("A", 50, cap_as_of="today"), _m("B", 50, sector_as_of="today"), _m("C", 50)], CFG
    )
    assert result.flags == {"cap-as-of-today", "sector-as-of-today"}
    assert result.flagged_names["cap-as-of-today"] == ("A",)
    assert result.flagged_names["sector-as-of-today"] == ("B",)


def test_od13_names_that_change_band_between_sources_are_listed() -> None:
    """Scenario: OD13 Point-in-time market cap and sector. EO13 count of changed names."""
    filings = [_m("A", 150), _m("B", 6), _m("C", 40)]
    today = [_m("A", 260, cap_as_of="today"), _m("B", 7), _m("C", 40, "Energy")]
    assert uni.compare_sources(filings, today, CFG) == ["A", "C"]


def test_ceiling_report_counts_200b_500b_and_none() -> None:
    members = [_m("A", 50), _m("B", 300), _m("C", 900)]
    assert uni.band_counts(members, CFG) == {"200B": 1, "500B": 2, "no_ceiling": 3}
