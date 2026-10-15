"""``sobres options scan-report`` end to end over the synthetic options world (0028, 0031).

The bundled world (``tests/fixtures/options/world.json``, synthetic and labelled so) has
BRVO releasing before the open on 2026-08-12, so the 2026-07-28 report holds it: eleven
sessions from 07-28 reach 08-12. Tests that need a second event move a copy of the world's
own events; expected values are dates off the NYSE calendar, the owner's Options Scanner
workbook cells, and arithmetic identities over the printed fields.
"""

from __future__ import annotations

import copy
import csv
import io
import json
from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import Any

import pandas as pd
import pytest
from openpyxl import load_workbook
from openpyxl.worksheet.worksheet import Worksheet

from sobres.cli.commands.options_scan_report import (
    OptionsScanReportParams,
    OptionsScanReportTable,
    scan_report,
)
from sobres.core.errors import ProviderError
from sobres.data.options.fixture import FixtureOptionsWorld
from sobres.registry import get_command
from tests.conftest import FIXTURES

Cli = Callable[..., Any]
RUN = "2026-07-28"
WORKBOOK = f"{RUN} - Options Scanner.xlsx"


def _json(cli: Cli, *args: str, env: dict[str, str] | None = None) -> dict[str, Any]:
    result = cli("options", "scan-report", "--as-of", RUN, *args, "--format", "json", env_extra=env)
    assert result.exit_code == 0, result.stderr
    return json.loads(result.stdout)  # type: ignore[no-any-return]


def _workbook(path: Path) -> Worksheet:
    sheet = load_workbook(path).active
    assert isinstance(sheet, Worksheet)
    return sheet


def _tickers(sheet: Worksheet) -> list[str]:
    """Column A from row 3 down to the first empty cell."""
    out: list[str] = []
    for (value,) in sheet.iter_rows(min_row=3, max_col=1, values_only=True):
        if value is None:
            break
        out.append(str(value))
    return out


def _world() -> FixtureOptionsWorld:
    world = FixtureOptionsWorld(FIXTURES)
    world.doc = copy.deepcopy(world.doc)
    return world


def _move(
    world: FixtureOptionsWorld, ticker: str, quarter: str, release_at: str, **fields: Any
) -> None:
    for e in world.doc["events"]:
        if e["security_id"] == ticker and e["fiscal_quarter"] == quarter:
            e["release_at"] = release_at
            e.update(fields)


def _run(
    make_context: Callable[..., Any], world: FixtureOptionsWorld | None = None, **params: Any
) -> OptionsScanReportTable:
    sources = {} if world is None else {"options_world": world}
    ctx = make_context(sources=sources)
    ctx.sleep = lambda _s: None
    return scan_report(OptionsScanReportParams(as_of=date(2026, 7, 28), **params), ctx)


# --- registry ---------------------------------------------------------------------------


def test_sr22_help_shows_defaults(cli: Cli) -> None:
    """Scenario: SR22 Parity and help."""
    command = get_command("options.scan_report")
    assert command.long_running and command.example
    text = " ".join(cli("options", "scan-report", "--help").stdout.split())
    for flag in ("--out", "--overwrite", "--as-of", "--regime-start", "--risk-free"):
        assert flag in text, flag
    assert "Default none: nothing is written" in text
    assert "Default off: an existing file is never replaced" in text
    assert "Default: the most recent NYSE session" in text
    assert "Default 2025-01-20" in text
    assert "Default nyse-nasdaq" in text  # 0031 MX2
    # the API route, the generated client and the UI form derive from the same declaration
    repo = FIXTURES.parents[1]
    assert command.route == "/api/v1/options/scan_report"
    openapi = json.loads((repo / "frontend" / "openapi.json").read_text(encoding="utf-8"))
    assert command.route in openapi["paths"]
    client = (repo / "frontend" / "src" / "api" / "schema.d.ts").read_text(encoding="utf-8")
    assert '"/api/v1/options/scan_report"' in client
    manifest = json.loads(
        (repo / "frontend" / "public" / "manifest.json").read_text(encoding="utf-8")
    )
    assert "/commands/options.scan_report" in json.dumps(manifest)


def test_sr4_universe_parity_with_options_scan(cli: Cli, make_context: Callable[..., Any]) -> None:
    """Scenario: SR4 Universe parity with options scan."""
    # DLTA (Health Care) releases BO 2026-08-10, so it is on the 2026-07-24 report
    tech = ("--sectors", "Information Technology")  # a sector filter both commands share
    # 0031 gives scan-report its own index and cap defaults (MX2); with the same flags the
    # gates are the same
    band = ("--index", "nasdaq100", "--cap-min", "5e9", "--cap-max", "200e9")
    report = cli(
        "options", "scan-report", "--as-of", "2026-07-24", *tech, *band, "--format", "json"
    )
    doc = json.loads(report.stdout)
    universe = json.loads(
        cli("options", "universe", "--as-of", "2026-07-24", *tech, "--format", "json").stdout
    )
    reasons = {r["ticker"]: r["reason"] for r in universe["rows"] if r["status"] != "included"}
    assert doc["coverage"]["universe_excluded_names"] == {"DLTA": "sector_excluded"}
    for name, reason in doc["coverage"]["universe_excluded_names"].items():
        assert reasons[name] == reason
    admitted = {r["ticker"] for r in universe["rows"] if r["status"] == "included"}
    assert {r["Ticker"] for r in doc["rows"]} <= admitted
    # the same SectorParams declaration: identical flags, defaults and help text
    scan = " ".join(cli("options", "scan", "--help").stdout.split())
    mine = " ".join(cli("options", "scan-report", "--help").stdout.split())
    for flag in ("--index", "--sectors", "--diversifier-sector", "--market"):
        assert flag in scan and flag in mine
    for phrase in ("Default all: every one of the eleven", "Default us"):
        assert phrase in scan and phrase in mine, phrase
    assert "Default nasdaq100" in scan and "Default nyse-nasdaq" in mine
    universe_help = " ".join(cli("options", "universe", "--help").stdout.split())
    for phrase in ("Default 5e9", "Default 200e9"):
        assert phrase in universe_help, phrase
    assert "Default none: every market cap" in mine and "Default none: no ceiling" in mine


# --- membership and rows ----------------------------------------------------------------


def test_sr3_unconfirmed_and_session_unknown_are_counted(make_context: Callable[..., Any]) -> None:
    """Scenario: SR3 Unconfirmed and session-unknown events are counted, not listed."""
    world = _world()
    extra = copy.deepcopy(next(e for e in world.doc["events"] if e["security_id"] == "ALFA"))
    extra.update(fiscal_quarter="2026Q9", version=1, release_at="2026-08-12T11:00:00+00:00")
    extra.update(session="BMO", status="estimated", time_uncertain=False)
    uncertain = dict(extra, security_id="CHLI", status="confirmed", time_uncertain=True)
    world.doc["events"] += [extra, uncertain]
    table = _run(make_context, world)
    assert [r["Ticker"] for r in table.rows] == ["BRVO"]
    assert table.coverage["skipped_unconfirmed"] == 1
    assert table.coverage["skipped_session_unknown"] == 1
    assert table.coverage["skipped_names"] == {
        "ALFA": "skipped_unconfirmed (estimated)",
        "CHLI": "skipped_session_unknown",
    }
    assert "skipped_unconfirmed 1" in " ".join(table.header_lines())


def test_sr27_an_event_revised_after_the_close_stays_on_its_report(
    make_context: Callable[..., Any],
) -> None:
    """Scenario: SR27 An event revised after the run date's close stays on its report."""
    world = _world()
    for e in world.doc["events"]:  # BRVO's 2026-08-12 release, re-stamped that evening
        if e["security_id"] == "BRVO" and e["release_at"].startswith("2026-08-12"):
            e["available_at"] = "2026-07-28T23:30:46+00:00"
    late = make_context(sources={"options_world": world})
    late.clock = lambda: _at("2026-07-29T14:00")
    table = scan_report(OptionsScanReportParams(as_of=date(2026, 7, 28)), late)
    assert [r["Ticker"] for r in table.rows] == ["BRVO"]
    assert table.coverage["revised_after_close"] == ["BRVO"]
    assert any("as known when the report was built" in n for n in table.notes)
    assert any(n.endswith("after the run date's close: BRVO") for n in table.notes)
    on_time = _run(make_context)
    assert on_time.coverage["revised_after_close"] == []


def _at(text: str) -> Any:
    from datetime import UTC, datetime

    return datetime.fromisoformat(text).replace(tzinfo=UTC)


def test_sr28_every_sector_by_default(cli: Cli) -> None:
    """Scenario: SR28 Every sector on request (0028). Revised by 0030.

    Scenario: SR28 Every sector by default.
    """
    # DLTA (Health Care) releases BO 2026-08-10: on the 2026-07-24 report
    base = ("options", "scan-report", "--as-of", "2026-07-24", "--format", "json")
    default = cli(*base)
    doc = json.loads(default.stdout)
    assert "DLTA" in {r["Ticker"] for r in doc["rows"]}
    assert doc["parameters"]["sectors"] == "all"
    assert doc["coverage"]["universe_excluded_names"] == {}
    every = cli(*base, "--all-sectors")
    assert json.loads(every.stdout)["rows"] == doc["rows"]
    assert "deprecated" in every.stderr
    tech = json.loads(cli(*base, "--sectors", "Information Technology").stdout)
    assert tech["coverage"]["universe_excluded_names"] == {"DLTA": "sector_excluded"}


def test_mxr1_the_report_is_the_days_buy_list(cli: Cli) -> None:
    """Scenario: MXR1 The report is that day's buy list (0031, D13).

    Membership stays 0028's (pinned on the NYSE calendar by SR1); the report for 2026-10-07
    names its own close as the entry, and the target date, read off the same calendar.
    """
    from sobres.core.options.calendar import nyse_calendar, report_events
    from tests.core.test_options_scan_report import _event

    cal = nyse_calendar([2026])
    ac = _event("AC21", date(2026, 10, 21), "AMC")
    bo = _event("BO22", date(2026, 10, 22), "BMO")
    assert report_events(cal, [ac, bo], date(2026, 10, 7)) == [ac, bo]
    result = cli("options", "scan-report", "--as-of", "2026-10-07", "--format", "json")
    assert result.exit_code == 0, result.stderr
    doc = json.loads(result.stdout)
    assert doc["parameters"]["entry_session"] == "2026-10-07"
    assert doc["target_date"] == "2026-10-21" and doc["reaction_session"] == "2026-10-22"
    table = cli("options", "scan-report", "--as-of", "2026-10-07", "--format", "table").stdout
    assert "buy at the 2026-10-07 close" in table and "target date 2026-10-21" in table


def test_mxr2_bought_group_and_wide_spread() -> None:
    """Scenario: MXR2 Bought group and a wide spread on the same row (0031)."""
    from sobres.core.options.scan_report import Bracket, GroupQuote, assemble_row, buy
    from tests.core.test_options_scan_report import _inputs

    quotes = {
        "Largest ITM": GroupQuote("O:TEST261106C00100000", 100.0, 2.40, 2.48),
        "Smallest OTM": GroupQuote("O:TEST261106C00101000", 101.0, 1.20, 1.25),
    }
    row = assemble_row(_inputs(close=100.60, bracket=Bracket(None, 100.0, 101.0), quotes=quotes))
    bought = buy(row)
    assert bought is not None
    assert bought["group"] == "Largest ITM" and bought["strike"] == 100.0
    assert bought["contract"] == "O:TEST261106C00100000" and not bought["candidate"]
    values = row.values()
    assert values["Exclude Reason"] == "Spread Wide: Largest ITM"
    assert values["Largest ITM Call Price"] == pytest.approx(2.44)
    assert values["Largest ITM Call IV"] is not None
    assert values["Largest ITM Target IV"] is not None


def test_mx4_scan_date_gate() -> None:
    """Scenario: MX4 Gate on the bracket at scan and entry (the scan-date half)."""
    from sobres.core.options.scan_report import Bracket, GroupQuote, assemble_row, buy
    from tests.core.test_options_scan_report import _inputs

    quotes = {
        "Largest ITM": GroupQuote("itm", 100.0, 3.10, 3.15),
        "Smallest OTM": GroupQuote("otm", 105.0, 1.20, 1.26),
    }
    row = assemble_row(_inputs(bracket=Bracket(None, 100.0, 105.0), quotes=quotes))
    assert row.values()["Exclude Reason"] == "Spread Wide: Smallest OTM"
    assert row.values()["Smallest OTM Call Price"] == pytest.approx(1.23)  # still filled
    bought = buy(row)
    assert bought is not None and bought["gate_failures"] == ["Smallest OTM"]
    assert not bought["candidate"]
    # a missing Smallest OTM fails the gate too, with its own reason only
    missing = assemble_row(_inputs(quotes={"Largest ITM": quotes["Largest ITM"]}))
    assert "Spread Wide: Smallest OTM" not in missing.reasons
    gated = buy(missing)
    assert gated is not None and gated["gate_failures"] == ["Smallest OTM"]
    # both within $0.05 and a target above the closing mid: bought at that mid (MX8)
    from sobres.core.options.features import RampHistory

    ramp = RampHistory("ok", (30.0, 30.0, 30.0), 3, 30.0, 3)  # lifts the target over the mid
    ok = assemble_row(_inputs(ramp=ramp))
    ok_buy = buy(ok)
    assert ok.reasons == () and ok_buy is not None and ok_buy["candidate"]
    assert ok_buy["entry_price"] == pytest.approx(6.20) and ok_buy["reason"] is None
    assert ok_buy["take_profit"] > 6.20 > ok_buy["stop"] == pytest.approx(0.70 * 6.20)


def test_mxr3_a_candidate_is_bought_at_the_closing_mid() -> None:
    """Scenario: MXR3 A candidate is bought at the closing mid: the worked row's 100 call at
    6.18 / 6.22 (a 6.20 mid) with a 30-point ramp lifting its target above 6.20."""
    from sobres.core.options.features import RampHistory
    from sobres.core.options.scan_report import assemble_row, buy
    from tests.core.test_options_scan_report import _inputs

    ramp = RampHistory("ok", (30.0, 30.0, 30.0), 3, 30.0, 3)
    bought = buy(assemble_row(_inputs(ramp=ramp)))
    assert bought is not None and bought["candidate"] and bought["reason"] is None
    assert bought["entry_price"] == pytest.approx(6.20)
    assert bought["target_price"] > 6.20 and bought["take_profit"] > 6.20
    assert bought["stop"] == pytest.approx(4.34)
    no_history = buy(assemble_row(_inputs(ramp=RampHistory("insufficient_history"))))
    assert no_history is not None and no_history["reason"] == "excluded"
    assert not no_history["candidate"]


def test_mx8_no_projected_profit_at_the_close() -> None:
    """Scenario: MX8 No projected profit (0031, D13): the SR8 worked row's 100 call projects
    4.93 against a 6.20 closing mid, so it is not bought."""
    from sobres.core.options.scan_report import assemble_row, buy
    from tests.core.test_options_scan_report import _inputs

    row = assemble_row(_inputs())
    bought = buy(row)
    assert bought is not None and bought["target_price"] == pytest.approx(
        4.93, abs=5e-3
    )  # SR8 cents
    assert (bought["candidate"], bought["reason"]) == (False, "no_projected_profit")
    assert bought["take_profit"] is None and bought["stop"] is None


def test_mx2_no_cap_band_by_default(make_context: Callable[..., Any]) -> None:
    """Scenario: MX2 No cap band by default (0031)."""
    world = _world()
    caps = {"ALFA": 300e6, "BRVO": 40e9, "CHLI": 900e9}
    for m in world.doc["members"]:
        m["market_cap"] = caps.get(m["security_id"], m["market_cap"])
    brvo = next(
        e
        for e in world.doc["events"]
        if e["security_id"] == "BRVO" and e["fiscal_quarter"] == "2026Q3"
    )
    for ticker, quarter in (("ALFA", "2026Q3"), ("CHLI", "2026Q3")):
        _move(world, ticker, quarter, brvo["release_at"], session=brvo["session"])
    table = _run(make_context, world)
    assert {"ALFA", "BRVO", "CHLI"} <= {r["Ticker"] for r in table.rows}
    assert table.parameters["cap_band"] is None
    assert table.parameters["index"] == "nyse-nasdaq"
    banded = _run(make_context, world, cap_min=1e9)
    assert banded.coverage["universe_excluded_names"] == {"ALFA": "cap_below_band"}
    assert banded.parameters["cap_band"] == {"cap_min": 1e9, "cap_max": None}


def test_sr29_file_csv_and_json_share_the_rank_order(
    cli: Cli, make_context: Callable[..., Any], tmp_path: Path
) -> None:
    """Scenario: SR29 Rows ranked by projected return, unranked rows last (every surface)."""
    world = _world()
    _move(world, "CHLI", "2026Q3", "2026-08-11T20:30:00+00:00")
    table = _run(make_context, world, out=tmp_path)
    tickers = [r["Ticker"] for r in table.rows]
    assert [d["ticker"] for d in table.details] == tickers
    ranks = [d.get("best_projected_return") for d in table.details]
    ranked = [r for r in ranks if r is not None]
    assert ranked == sorted(ranked, reverse=True)
    assert ranks[: len(ranked)] == ranked  # unranked rows come last
    for row, detail in zip(table.rows, table.details, strict=True):
        for g, group in detail.get("groups", {}).items():
            price, target = row[f"{g} Call Price"], row[f"{g} Target Call Price"]
            if price and target:
                assert group["projected_return"] == pytest.approx(target / price - 1)
    sheet = _workbook(tmp_path / WORKBOOK)
    assert _tickers(sheet) == tickers
    assert any("not a probability of profit" in n for n in table.notes)


def test_sr10_one_target_date_per_report(make_context: Callable[..., Any]) -> None:
    """Scenario: SR10 Every row of a report shares one target date."""
    world = _world()
    _move(world, "CHLI", "2026Q3", "2026-08-11T20:30:00+00:00")  # AC 08-11 reacts 08-12
    table = _run(make_context, world)
    rows = [(r["Ticker"], r["Earnings Date"], r["Before Open/ After Close"]) for r in table.rows]
    # BRVO is priced and ranked; CHLI has no AC-side history here, so it follows (SR29)
    assert rows == [("BRVO", "2026-08-12", "BO"), ("CHLI", "2026-08-11", "AC")]
    assert table.target_date == "2026-08-11" and table.reaction_session == "2026-08-12"
    lines = table.header_lines()
    assert lines[0] == (
        "scan report 2026-07-28: releases AC 2026-08-11 and BO 2026-08-12 "
        "(reaction session 2026-08-12; buy at the 2026-07-28 close)"
    )
    assert lines[1].startswith("target date 2026-08-11 close; rate ")
    assert any("holds the spot at the run date's close" in n and "mid" in n for n in lines)


def test_sr17_one_provider_failure_does_not_end_the_report(
    make_context: Callable[..., Any],
) -> None:
    """Scenario: SR17 One name's provider failure does not end the report."""
    world = _world()
    _move(world, "CHLI", "2026Q3", "2026-08-11T20:30:00+00:00")
    healthy = _run(make_context, world)
    ctx = make_context(sources={"options_world": world, "options": _Failing(world, {"CHLI"})})
    table = scan_report(OptionsScanReportParams(as_of=date(2026, 7, 28)), ctx)
    by = {r["Ticker"]: r for r in table.rows}
    chli = by["CHLI"]
    assert chli["Exclude Reason"] == "Provider Error"
    assert chli["Market Cap"] and chli["Last Closing Price"] and chli["Earnings Date"]
    assert chli["Before Open/ After Close"] == "AC"
    assert all(
        v is None for k, v in chli.items() if k.split(" ")[0] in {"ATM", "Largest", "Smallest"}
    )
    assert by["BRVO"] == {r["Ticker"]: r for r in healthy.rows}["BRVO"]
    assert any("Provider Error" in n and "CHLI" in n for n in table.notes)
    every = make_context(
        sources={"options_world": world, "options": _Failing(world, {"CHLI", "BRVO"})}
    )
    with pytest.raises(ProviderError):
        scan_report(OptionsScanReportParams(as_of=date(2026, 7, 28)), every)


def test_sr11_rate_is_sourced_dated_and_never_zero(
    cli: Cli, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Scenario: SR11 The rate is sourced, dated and never zero."""
    from sobres.cli.commands import optimize

    stale = pd.Series([0.0412], index=pd.DatetimeIndex([pd.Timestamp("2026-06-08")]))

    def fifty_days_old(*_a: Any, **_k: Any) -> tuple[float, str, pd.Series]:
        return 0.0412, "Ken French RF (1-month T-bill, USD), 2026-06-08..2026-06-08", stale

    monkeypatch.setattr(optimize, "resolve_risk_free", fifty_days_old)
    loud = cli("options", "scan-report", "--as-of", RUN, "--format", "json")
    quiet = cli(
        "--log-level", "error", "options", "scan-report", "--as-of", RUN, "--format", "json"
    )
    assert loud.exit_code == quiet.exit_code == 0
    assert "scan_report.rate_stale" in loud.stderr
    assert "scan_report.rate_stale" not in quiet.stderr
    assert loud.stdout == quiet.stdout
    rate = json.loads(loud.stdout)["rate"]
    assert rate["source"] == "Ken French RF" and rate["observed"] == "2026-06-08"
    assert rate["annual"] == 0.0412 and rate["continuous"] == pytest.approx(
        0.04037, abs=1e-5
    )  # ln(1.0412) to 5 places

    def unavailable(*_a: Any, **_k: Any) -> Any:
        raise ProviderError("no risk-free proxy could be fetched", provider="ken_french")

    monkeypatch.setattr(optimize, "resolve_risk_free", unavailable)
    failed = cli("options", "scan-report", "--as-of", RUN)
    assert failed.exit_code == 5
    assert "--risk-free" in failed.stderr and "fred_api_key" in failed.stderr
    given = _json(cli, "--risk-free", "0.04")
    assert given["rate"]["source"] == "given --risk-free"


# --- the file ---------------------------------------------------------------------------


def test_xl9_options_scanner_workbook(cli: Cli, tmp_path: Path) -> None:
    """Scenario: XL9 The Options Scanner workbook (0029).

    It supersedes 0028's Scenario: SR18 Header rows match the owner's sheet: the header rows
    are now the template's own cells, checked below.
    """
    out = tmp_path / "reports" / "new"
    doc = _json(cli, "--out", str(out))
    path = out / WORKBOOK
    assert doc["file"] == str(path)
    assert sorted(p.name for p in out.iterdir()) == [WORKBOOK]  # no CSV file
    sheet = _workbook(path)
    assert [sheet.cell(2, c).value for c in (1, 6, 21)] == [
        "Ticker", "Call Description", "Exclude Reason",
    ]  # fmt: skip
    assert (sheet["F1"].value, sheet["K1"].value, sheet["P1"].value) == (
        "ATM ", "Largest ITM ", "Smallest OTM",
    )  # fmt: skip
    assert _tickers(sheet) == [r["Ticker"] for r in doc["rows"]] == ["BRVO"]
    row = doc["rows"][0]
    assert sheet["A3"].value == "BRVO"
    assert sheet["B3"].value == row["Market Cap"] == 45_000_000_000
    assert sheet["C3"].value == pytest.approx(row["Last Closing Price"])
    assert sheet["D3"].value.date() == date(2026, 8, 12)  # an Excel date
    assert sheet["E3"].value == "BO"
    for col, group in ((6, "ATM"), (11, "Largest ITM"), (16, "Smallest OTM")):
        fields = ("Call Description", "Call Price", "Call IV", "Target IV", "Target Call Price")
        for offset, name in enumerate(fields):
            want = row[f"{group} {name}"]
            got = sheet.cell(3, col + offset).value
            assert got == (pytest.approx(want) if isinstance(want, float) else want), (group, name)
    assert sheet["U3"].value == row["Exclude Reason"]
    for r in sheet.iter_rows():
        for cell in r:
            assert "investment advice" not in str(cell.value or "").lower()


def test_sr19_rerunning_a_day(cli: Cli, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Scenario: SR19 Re-running a day."""
    _json(cli, "--out", str(tmp_path))
    path = tmp_path / WORKBOOK
    before = path.read_bytes()
    again = cli("options", "scan-report", "--as-of", RUN, "--out", str(tmp_path))
    assert again.exit_code == 2 and "--overwrite" in again.stderr
    assert path.read_bytes() == before
    assert _json(cli, "--out", str(tmp_path), "--overwrite")["file"] == str(path)
    usage = cli("options", "scan-report", "--as-of", RUN, "--overwrite")
    assert usage.exit_code == 2 and "--overwrite requires --out" in usage.stderr

    from sobres.cli import excel

    def broken(*_a: Any, **_k: Any) -> Any:
        raise OSError("disk full")

    monkeypatch.setattr(excel.os, "replace", broken)
    other = tmp_path / "other"
    failed = cli("options", "scan-report", "--as-of", RUN, "--out", str(other))
    assert failed.exit_code != 0
    assert list(other.iterdir()) == []  # no partial file, no temp file left behind


def test_sr26_flat_csv_on_stdout(cli: Cli) -> None:
    """Scenario: SR26 Flat CSV on stdout."""
    result = cli("options", "scan-report", "--as-of", RUN, "--format", "csv")
    assert result.exit_code == 0
    reader = csv.DictReader(io.StringIO(result.stdout))
    rows = list(reader)
    assert reader.fieldnames is not None and len(reader.fieldnames) == 21
    assert "ATM Call Description" in reader.fieldnames
    assert "Smallest OTM Target Call Price" in reader.fieldnames
    assert rows[0]["Ticker"] == "BRVO"
    assert "Not investment advice" not in result.stdout
    table = cli("options", "scan-report", "--as-of", RUN, "--format", "table")
    assert table.stdout.rstrip().endswith("Not investment advice.")


def test_sr20_empty_day_writes_headers_only(cli: Cli, tmp_path: Path) -> None:
    """Scenario: SR20 An empty day is a file, not an error."""
    for level in ("warning", "debug"):
        result = cli(
            "--log-level", level, "options", "scan-report", "--as-of", "2026-09-15",
            "--out", str(tmp_path / level), "--format", "json",
        )  # fmt: skip
        assert result.exit_code == 0, result.stderr
        doc = json.loads(result.stdout)
        assert doc["rows"] == [] and doc["empty"] is True
    sheet = _workbook(tmp_path / "warning" / "2026-09-15 - Options Scanner.xlsx")
    assert sheet["A2"].value == "Ticker"
    assert all(c.value is None for r in sheet.iter_rows(min_row=3) for c in r)
    table = cli("options", "scan-report", "--as-of", "2026-09-15", "--format", "table")
    assert "report empty" in table.stdout


def test_sr21_reproducible_across_runs_and_log_levels(cli: Cli, tmp_path: Path) -> None:
    """Scenario: SR21 Reproducible."""
    outputs = []
    for n, level in enumerate(("warning", "error", "debug")):
        out = tmp_path / str(n)
        result = cli(
            "--log-level", level, "options", "scan-report", "--as-of", RUN, "--out", str(out),
            "--format", "csv",
        )  # fmt: skip
        assert result.exit_code == 0
        outputs.append((result.stdout, (out / WORKBOOK).read_bytes()))
    assert outputs[0] == outputs[1] == outputs[2]


def test_sr23_explicit_non_session_is_a_usage_error(cli: Cli) -> None:
    """Scenario: SR23 Default and explicit run dates (the CLI side)."""
    result = cli("options", "scan-report", "--as-of", "2026-10-10")
    assert result.exit_code == 2 and "2026-10-10 is not an NYSE session" in result.stderr


def test_json_carries_the_ramp_the_rate_and_each_group(cli: Cli) -> None:
    """Scenario: SR12 Ramp offsets follow the reaction session (the JSON it promises)."""
    doc = _json(cli)
    detail = doc["details"][0]
    ramp = detail["ramp"]
    assert ramp["status"] == "ok" and len(ramp["ramps"]) == 3
    assert ramp["median"] == sorted(ramp["ramps"])[1]
    for event in ramp["events"]:
        assert event["iv_source"] in {"inverted", "vendor"}
        assert event["ramp"] == pytest.approx(100 * (event["iv_target"] - event["iv_entry"]))
    groups = detail["groups"]
    assert set(groups) == {"ATM", "Largest ITM", "Smallest OTM"}
    itm = groups["Largest ITM"]
    row = doc["rows"][0]
    assert row["Largest ITM Call Price"] == pytest.approx((itm["bid"] + itm["ask"]) / 2)
    assert row["Largest ITM Target IV"] == pytest.approx(
        row["Largest ITM Call IV"] + ramp["median"] / 100
    )
    assert doc["parameters"]["calendar_version"] and doc["rate"]["convention"]


class _Failing:
    """The world's options port, except ``contracts`` for ``fail`` raises a provider error."""

    def __init__(self, world: Any, fail: set[str]) -> None:
        self.world, self.fail = world, fail
        self.name, self.capabilities = world.name, world.capabilities

    def contracts(self, underlying_id: str, as_of: date, **bounds: Any) -> Any:
        if underlying_id in self.fail:
            raise ProviderError("options contracts timed out after 5 attempts", provider="massive")
        return self.world.contracts(underlying_id, as_of, **bounds)

    def eod_quotes(self, contract_ids: Any, session: date, budget: Any) -> Any:
        return self.world.eod_quotes(contract_ids, session, budget)
