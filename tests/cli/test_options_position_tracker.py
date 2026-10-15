"""``sobres options position tracker`` and the IVs ``position record`` saves (0029 PT1 to PT7).

The world here is a small synthetic one built in the test (one name, PTWO), so every input
of the worked row is visible:

- PT2: the 100 call expiring 2026-11-06, bought at 6.20 on 2026-10-07 with the underlying at
  101.30, a 4.00% simple rate (continuous ln 1.04), and prior ramps +3.1, -0.4 and +2.2 IV
  points. On 2026-10-21 the underlying closes at 103.10 and the call's mid is 5.40.
- Time is Act/252 over NYSE sessions: 2026-10-07 to 2026-11-06 is 22 sessions, 2026-10-21 to
  2026-11-06 is 12.
- The expected IVs come from inverting the Black-Scholes closed form in an independent
  script (0029 review notes): 6.20 -> 0.4511 at T = 22/252, 5.40 -> 0.3981 at T = 12/252,
  both with r = ln(1.04). Target IV = 0.4511 + median(3.1, -0.4, 2.2) / 100 = 0.4731.

The ramp history is an input here (``_ramp_at`` is replaced by the three ramps), because
0028's tests own how a ramp is measured; this file owns what the tracker does with it.
Run dates after the real today are passed through ``model_construct``: the ``--as-of``
validator refuses a future date against the wall clock, which these dates may still be.
"""

from __future__ import annotations

import copy
import json
from collections.abc import Callable
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pandas as pd
import pytest
from openpyxl import load_workbook
from openpyxl.worksheet.worksheet import Worksheet

from sobres.cli.commands import options_position_tracker as tracker
from sobres.cli.commands.options import OptionsPositionRecordParams, position_record
from sobres.cli.commands.options_position_tracker import (
    OptionsPositionTrackerParams,
    OptionsPositionTrackerTable,
    position_tracker,
)
from sobres.core.options.features import RampHistory
from sobres.data.options.fixture import FixtureOptionsWorld
from sobres.data.storage.base import PaperPositionRecord
from sobres.registry import get_command
from tests.conftest import FIXTURES

Cli = Callable[..., Any]
CONTRACT = "PTWO261106C00100000"
RUN = date(2026, 10, 21)
IV_PURCHASE = 0.4511
IV_TARGET = 0.4731
IV_CURRENT = 0.3981
FOUR_PLACES = 5e-5  # the spec states the closed-form IVs to four decimals
RAMPS = RampHistory("ok", (3.1, -0.4, 2.2), 2, 2.2, 3)


def _world(*, dividend: str | None = None, quote: bool = True) -> FixtureOptionsWorld:
    world = FixtureOptionsWorld(FIXTURES)
    doc = copy.deepcopy(world.doc)
    event = copy.deepcopy(doc["events"][0])
    event.update(
        security_id="PTWO",
        fiscal_quarter="2026Q3",
        version=1,
        release_at="2026-10-22T12:00:00+00:00",
        session="BMO",
        status="confirmed",
        time_uncertain=False,
        published_at="2026-09-01T12:00:00+00:00",
        observed_at="2026-09-01T12:00:00+00:00",
        available_at="2026-09-01T12:00:00+00:00",
    )
    doc["events"].append(event)
    doc["members"].append(
        {"security_id": "PTWO", "sector": "Information Technology", "market_cap": 9e9}
    )
    doc["closes"]["PTWO"] = [
        ["2026-10-01", 99.0],
        ["2026-10-07", 101.30],
        ["2026-10-09", 102.0],
        ["2026-10-21", 103.10],
    ]
    rows = [[CONTRACT, "2026-11-06", "C", 100.0, 5.35, 5.45, 10, 10, None, None]]
    doc["quotes"]["PTWO"] = {"2026-10-21": rows if quote else []}
    doc.setdefault("dividends", {})["PTWO"] = {
        "history": [],
        "declared": [] if dividend is None else [dividend],
    }
    world.doc = doc
    return world


@pytest.fixture
def four_percent(monkeypatch: pytest.MonkeyPatch) -> None:
    """The 0015 proxy at 4.00% simple, observed before every session used here."""
    from sobres.cli.commands import optimize

    series = pd.Series([0.04], index=pd.DatetimeIndex([pd.Timestamp("2026-09-30")]))

    def rate(*_a: Any, **_k: Any) -> tuple[float, str, pd.Series]:
        return 0.04, "Ken French RF (1-month T-bill, USD)", series

    monkeypatch.setattr(optimize, "resolve_risk_free", rate)
    monkeypatch.setattr(tracker, "_ramp_at", lambda *_a, **_k: RAMPS)


def _ctx(make_context: Callable[..., Any], world: FixtureOptionsWorld) -> Any:
    ctx = make_context(sources={"options_world": world})
    ctx.sleep = lambda _s: None
    return ctx


def _record(ctx: Any, **fields: Any) -> Any:
    params = {
        "ticker": "PTWO",
        "quarter": "2026Q3",
        "contract": CONTRACT,
        "contracts": 1,
        "entry": date(2026, 10, 7),
        "entry_price": 6.20,
        "exit_by": date(2026, 10, 21),
    }
    params.update(fields)
    return position_record(OptionsPositionRecordParams(**params), ctx)


def _position(pid: str, entry: date, **fields: Any) -> PaperPositionRecord:
    return PaperPositionRecord(
        id=pid,
        security_id="PTWO",
        fiscal_quarter="2026Q3",
        contract_id=CONTRACT,
        contracts=1,
        entry_session=entry,
        entry_price=6.20,
        exit_deadline=fields.pop("exit_by", date(2026, 10, 21)),
        actor="jj",
        **fields,
    )


def _track(ctx: Any, run: date = RUN, **params: Any) -> OptionsPositionTrackerTable:
    p = OptionsPositionTrackerParams.model_construct(
        as_of=run, out=params.pop("out", None), overwrite=params.pop("overwrite", False)
    )
    return position_tracker(p, ctx)


def _sheet(path: Path) -> Worksheet:
    sheet = load_workbook(path).active
    assert isinstance(sheet, Worksheet)
    return sheet


# --- PT1 ----------------------------------------------------------------------------------


def test_pt1_open_closed_and_future_positions(
    make_context: Callable[..., Any], four_percent: None
) -> None:
    """Scenario: PT1 Open, closed and future positions."""
    ctx = _ctx(make_context, _world())
    repo = ctx.storage.paper_positions
    repo.record(_position("open1007", date(2026, 10, 7), exit_by=date(2026, 10, 22)))
    repo.record(_position("closed1009", date(2026, 10, 9)))
    repo.close("closed1009", exit_session=date(2026, 10, 20), exit_price=5.0, actor="jj")
    repo.record(_position("future1022", date(2026, 10, 22), exit_by=date(2026, 10, 30)))
    repo.record(_position("overdue1001", date(2026, 10, 1), exit_by=date(2026, 10, 15)))
    table = _track(ctx)
    assert sorted(d["id"] for d in table.details) == ["open1007", "overdue1001"]
    by_id = {d["id"]: d for d in table.details}
    assert by_id["overdue1001"]["status"] == "overdue"
    # same earnings date and ticker: entry session orders the rows
    assert [d["id"] for d in table.details] == ["overdue1001", "open1007"]

    saturday = datetime(2026, 10, 24, 16, 0, tzinfo=UTC)
    ctx.clock = lambda: saturday
    default = position_tracker(OptionsPositionTrackerParams.model_construct(), ctx)
    assert default.run_date == "2026-10-23"


# --- PT2 and PT3 ---------------------------------------------------------------------------


def test_pt3_ivs_saved_at_record_and_listed(
    make_context: Callable[..., Any], four_percent: None, cli: Cli
) -> None:
    """Scenario: PT3 Saved at record, shown by list."""
    ctx = _ctx(make_context, _world())
    recorded = _record(ctx).rows[0]
    assert recorded["iv_at_purchase"] == pytest.approx(IV_PURCHASE, abs=FOUR_PLACES)
    assert recorded["target_iv"] == pytest.approx(IV_TARGET, abs=FOUR_PLACES)
    assert recorded["iv_source"] == "recorded" and recorded["iv_note"] is None
    stored = ctx.storage.paper_positions.get(recorded["id"])
    assert stored.iv_at_purchase == pytest.approx(IV_PURCHASE, abs=FOUR_PLACES)
    assert stored.target_iv - stored.iv_at_purchase == pytest.approx(0.022)
    from sobres.cli.commands.options import OptionsPositionListParams, position_list

    listed = position_list(OptionsPositionListParams(), ctx).rows
    assert listed[0]["iv_at_purchase"] == recorded["iv_at_purchase"]
    assert listed[0]["target_iv"] == recorded["target_iv"]

    payer = _ctx(make_context, _world(dividend="2026-10-30"))
    row = _record(payer).rows[0]
    assert row["iv_at_purchase"] is None and row["target_iv"] is None
    assert row["iv_note"] == "Dividend"
    assert payer.storage.paper_positions.get(row["id"]) is not None  # recorded anyway


def _scan_quote(world: FixtureOptionsWorld) -> FixtureOptionsWorld:
    """Add the 2026-10-08 scan date (S-10 of the BO 10/22 release): close 101.30 and the
    100 call at 6.18 / 6.22, a 6.20 mid."""
    world.doc["closes"]["PTWO"].append(["2026-10-08", 101.30])
    world.doc["closes"]["PTWO"].sort()
    row = [CONTRACT, "2026-11-06", "C", 100.0, 6.18, 6.22, 10, 10, None, None]
    world.doc["quotes"]["PTWO"]["2026-10-08"] = [row]
    return world


def test_mx16_record_saves_target_and_strategy(
    make_context: Callable[..., Any], four_percent: None
) -> None:
    """Scenario: MX16, the record half (0031): ``position record`` saves the strategy and the
    target price the scan report computed.

    Known answer from the closed form in an independent script: at the 2026-10-08 scan the
    6.20 mid inverts to IV 0.462442 over 21 sessions (to 2026-11-06) with r = ln(1.04); plus
    the 2.2-point median ramp, 0.484442, valued at S-1 (2026-10-21, 12 sessions) with the spot
    held at 101.30: Black-Scholes 5.0235.
    """
    ctx = _ctx(make_context, _scan_quote(_world()))
    row = _record(ctx).rows[0]
    assert row["strategy"] == "max-itm-call"
    assert row["target_price"] == pytest.approx(5.0235, abs=5e-4)  # stated to four places
    stored = ctx.storage.paper_positions.get(row["id"])
    assert stored.strategy == "max-itm-call"
    assert stored.target_price == pytest.approx(5.0235, abs=5e-4)  # stated to four places
    given = _record(ctx, target_price=6.0).rows[0]
    assert given["target_price"] == 6.0  # read off the Options Scanner, saved as given
    unmanaged = _record(ctx, strategy="none").rows[0]
    assert (unmanaged["strategy"], unmanaged["target_price"]) == (None, None)
    # no scan-date quote: recorded anyway, with no target and a note saying what to do
    bare = _ctx(make_context, _world())
    table = _record(bare)
    assert table.rows[0]["target_price"] is None
    assert any("no target price saved (No Quote)" in n for n in table.notes)
    with pytest.raises(ValueError, match="--target-price needs --strategy max-itm-call"):
        OptionsPositionRecordParams(
            ticker="PTWO", quarter="2026Q3", contract=CONTRACT, contracts=1,
            entry=date(2026, 10, 9), entry_price=6.2, exit_by=date(2026, 10, 21),
            strategy="none", target_price=6.0,
        )  # fmt: skip


def test_pt3_a_provider_failure_never_blocks_recording(
    make_context: Callable[..., Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    from sobres.cli.commands import optimize
    from sobres.core.errors import ProviderError

    def down(*_a: Any, **_k: Any) -> Any:
        raise ProviderError("no risk-free proxy could be fetched", provider="ken_french")

    monkeypatch.setattr(optimize, "resolve_risk_free", down)
    ctx = _ctx(make_context, _world())
    row = _record(ctx).rows[0]
    assert (row["iv_at_purchase"], row["target_iv"], row["iv_note"]) == (
        None, None, "Provider Error",
    )  # fmt: skip
    unparsed = _record(ctx, contract="not-a-contract").rows[0]
    assert unparsed["iv_note"] == "IV Unavailable"


def test_pt2_worked_row_hand_computed(
    make_context: Callable[..., Any], four_percent: None, tmp_path: Path
) -> None:
    """Scenario: PT2 Worked row, hand-computed from the closed form."""
    ctx = _ctx(make_context, _world())
    _record(ctx)
    table = _track(ctx, out=tmp_path)
    row = table.rows[0]
    assert row["Last Closing Price"] == 103.10 and row["Purchase Price"] == 6.20
    assert row["IV at Purchase"] == pytest.approx(IV_PURCHASE, abs=FOUR_PLACES)
    assert row["Target IV"] == pytest.approx(IV_TARGET, abs=FOUR_PLACES)
    assert row["Current Price"] == pytest.approx(5.40)
    assert row["Current IV"] == pytest.approx(IV_CURRENT, abs=FOUR_PLACES)
    assert row["Earnings Date"] == "2026-10-22" and row["Before Open/ After Close"] == "BO"
    assert table.details[0]["iv_source"] == "recorded"
    path = tmp_path / "2026-10-21 - Position Tracker.xlsx"
    assert table.file == str(path)
    sheet = _sheet(path)
    assert sheet["A2"].value == "PTWO"
    assert sheet["B2"].value == pytest.approx(103.10)
    assert sheet["C2"].value.date() == date(2026, 10, 22)
    assert sheet["D2"].value == "BO"
    assert sheet["E2"].value == "PTWO 2026-11-06 100 C"
    assert sheet["F2"].value == pytest.approx(6.20)
    assert sheet["G2"].value == pytest.approx(IV_PURCHASE, abs=FOUR_PLACES)
    assert sheet["H2"].value == pytest.approx(IV_TARGET, abs=FOUR_PLACES)
    assert sheet["I2"].value == pytest.approx(5.40)
    assert sheet["J2"].value == pytest.approx(IV_CURRENT, abs=FOUR_PLACES)
    assert sheet["A3"].value is None


# --- PT4 to PT6 ----------------------------------------------------------------------------


def test_pt4_pre_0029_position_is_computed_not_rewritten(
    make_context: Callable[..., Any], four_percent: None
) -> None:
    """Scenario: PT4 Pre-0029 position."""
    ctx = _ctx(make_context, _world())
    before = ctx.storage.paper_positions.record(_position("old", date(2026, 10, 7)))
    assert before.iv_at_purchase is None
    table = _track(ctx)
    row, detail = table.rows[0], table.details[0]
    assert row["IV at Purchase"] == pytest.approx(IV_PURCHASE, abs=FOUR_PLACES)
    assert row["Target IV"] == pytest.approx(IV_TARGET, abs=FOUR_PLACES)
    assert detail["iv_source"] == "computed" and row["IV Source"] == "computed"
    doc = json.loads(table.model_dump_json())
    assert doc["details"][0]["iv_source"] == "computed"
    assert ctx.storage.paper_positions.get("old") == before


def test_pt5_no_quote_today(make_context: Callable[..., Any], four_percent: None) -> None:
    """Scenario: PT5 No quote today."""
    ctx = _ctx(make_context, _world(quote=False))
    _record(ctx)
    table = _track(ctx)
    row = table.rows[0]
    assert row["Current Price"] is None and row["Current IV"] is None
    assert "No Quote" in table.details[0]["notes"] and "No Quote" in row["Notes"]
    for column in ("Ticker", "Last Closing Price", "Earnings Date", "Call Description"):
        assert row[column] is not None, column
    assert row["IV at Purchase"] is not None and row["Target IV"] is not None


def test_pt6_nothing_open(
    make_context: Callable[..., Any], four_percent: None, tmp_path: Path
) -> None:
    """Scenario: PT6 Nothing open."""
    ctx = _ctx(make_context, _world())
    ctx.storage.paper_positions.record(_position("p", date(2026, 10, 7)))
    ctx.storage.paper_positions.close(
        "p", exit_session=date(2026, 10, 9), exit_price=7.0, actor="jj"
    )
    table = _track(ctx, out=tmp_path)
    assert table.rows == [] and table.empty
    assert any("no open paper positions" in line for line in table.header_lines())
    sheet = _sheet(tmp_path / "2026-10-21 - Position Tracker.xlsx")
    assert sheet["A1"].value == "Ticker"
    assert all(c.value is None for r in sheet.iter_rows(min_row=2) for c in r)


# --- PT7 -----------------------------------------------------------------------------------


def test_pt7_parity_and_help(cli: Cli, tmp_path: Path) -> None:
    """Scenario: PT7 Parity and help."""
    command = get_command("options.position.tracker")
    assert command.example and command.uses_providers and command.long_running
    text = " ".join(cli("options", "position", "tracker", "--help").stdout.split())
    for flag in ("--as-of", "--out", "--overwrite", "--refresh", "--format"):
        assert flag in text, flag
    assert "Default none: nothing is written" in text
    assert "Default off: an existing file is never replaced" in text
    assert "Default: the most recent NYSE session" in text
    repo = FIXTURES.parents[1]
    assert command.route == "/api/v1/options/position/tracker"
    openapi = json.loads((repo / "frontend" / "openapi.json").read_text(encoding="utf-8"))
    assert command.route in openapi["paths"]
    client = (repo / "frontend" / "src" / "api" / "schema.d.ts").read_text(encoding="utf-8")
    assert f'"{command.route}"' in client
    manifest = json.loads(
        (repo / "frontend" / "public" / "manifest.json").read_text(encoding="utf-8")
    )
    assert "/commands/options.position.tracker" in json.dumps(manifest)

    usage = cli("options", "position", "tracker", "--overwrite")
    assert usage.exit_code == 2 and "--overwrite requires --out" in usage.stderr
    weekend = cli("options", "position", "tracker", "--as-of", "2026-10-10")
    assert weekend.exit_code == 2 and "not an NYSE session" in weekend.stderr
    empty = cli(
        "options", "position", "tracker", "--as-of", "2026-07-28", "--out", str(tmp_path),
        "--format", "json",
    )  # fmt: skip
    assert empty.exit_code == 0, empty.stderr
    assert json.loads(empty.stdout)["rows"] == []
    again = cli("options", "position", "tracker", "--as-of", "2026-07-28", "--out", str(tmp_path))
    assert again.exit_code == 2 and "--overwrite" in again.stderr


def test_dates_in_the_workbook_are_dates(
    make_context: Callable[..., Any], four_percent: None, tmp_path: Path
) -> None:
    ctx = _ctx(make_context, _world())
    _record(ctx)
    _track(ctx, out=tmp_path)
    sheet = _sheet(tmp_path / "2026-10-21 - Position Tracker.xlsx")
    assert sheet["C2"].is_date and sheet["C2"].number_format == "mm-dd-yy"
