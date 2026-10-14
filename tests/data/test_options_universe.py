"""Universe band, sector, study window, listing venue and as-of-today flags.

Scenarios: EO13 Universe by market cap, sector and study window; OD13
Point-in-time market cap and sector; UL1 Only US-listed names are admitted; UL2 An unknown
venue is excluded and counted; UL4 `--market any` admits every venue
"""

from __future__ import annotations

from datetime import date

from sobres.core.options import universe as uni
from sobres.core.options.models import UniverseMember

TECH = "Information Technology"
CFG = uni.UniverseConfig(sectors=(TECH,))  # 0018 tech-only, to test the sector gate


def _m(sid: str, cap_b: float, sector: str = TECH, **kw: object) -> UniverseMember:
    kw.setdefault("us_listed", True)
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


def test_bh1_default_config_admits_every_gics_sector() -> None:
    """Scenario: BH1 Every sector by default."""
    names = [_m(f"S{i}", 50, sector) for i, sector in enumerate(uni.GICS_SECTOR_NAMES)]
    assert len(uni.GICS_SECTOR_NAMES) == 11
    assert len(uni.resolve_universe(names, uni.UniverseConfig()).included) == 11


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


def test_ul1_only_us_listed_names_are_admitted() -> None:
    """Scenario: UL1 Only US-listed names are admitted."""
    result = uni.resolve_universe(
        [
            _m("NASDAQ", 50, exchange="NMS"),
            _m("NYSE", 50, exchange="NYQ"),
            _m("OTC", 50, exchange="PNK", us_listed=False),
            _m("SWISS", 50, exchange="EBS", us_listed=False),
        ],
        CFG,
    )
    assert result.included == ("NASDAQ", "NYSE")
    assert result.excluded == {"OTC": "not_us_listed", "SWISS": "not_us_listed"}
    assert result.coverage == {"included": 2, "not_us_listed": 2}


def test_ul2_an_unknown_venue_is_excluded_and_counted() -> None:
    """Scenario: UL2 An unknown venue is excluded and counted."""
    result = uni.resolve_universe(
        [_m("NOVENUE", 50, us_listed=None), _m("FOREIGN_ENERGY", 50, "Energy", us_listed=False)],
        CFG,
    )
    assert result.excluded == {
        "NOVENUE": "listing_unknown",
        "FOREIGN_ENERGY": "not_us_listed",  # listing is tested before sector
    }
    assert result.coverage == {"included": 0, "listing_unknown": 1, "not_us_listed": 1}


def test_ul4_market_any_admits_every_venue() -> None:
    """Scenario: UL4 `--market any` admits every venue."""
    members = [_m("OTC", 50, us_listed=False), _m("NOVENUE", 50, us_listed=None)]
    assert uni.resolve_universe(members, uni.UniverseConfig(us_only=False)).included == (
        "OTC",
        "NOVENUE",
    )
    # the ceiling report keeps the listing rule it was given
    assert uni.band_counts(members, CFG) == {"200B": 0, "500B": 0, "no_ceiling": 0}
    assert uni.band_counts(members, uni.UniverseConfig(us_only=False)) == {
        "200B": 2,
        "500B": 2,
        "no_ceiling": 2,
    }
