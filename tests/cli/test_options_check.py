"""``sobres options check`` (0031 MX10, MX11, MX16, and the entry half of MX4).

The quotes are a synthetic intraday section added to a copy of the bundled synthetic world
(``tests/fixtures/options/world.json``), so every price in a decision is visible here. The
entry candidates are the ``S-10`` scan report's rows; ``tests/cli/test_options_scan_report.py``
owns how a scan builds them, so here they are given directly (``_candidates`` replaced).

Expected levels are the design 6 example: target 6.00 and an entry mid of 4.00 give a max
projected profit of 2.00, a take-profit of 4.00 + 0.75 * 2.00 = 5.50 and a stop of
0.70 * 4.00 = 2.80.
"""

from __future__ import annotations

import copy
import json
from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, date, datetime
from typing import Any

import pytest

from sobres.cli import context as context_module
from sobres.cli.commands import options_check
from sobres.cli.commands.options_check import (
    Candidate,
    OptionsCheckParams,
    OptionsCheckTable,
)
from sobres.data.options.fixture import FixtureOptionsWorld
from sobres.data.storage.base import PaperPositionRecord
from sobres.registry import get_command
from tests.conftest import FIXTURES

Cli = Callable[..., Any]
ENTRY_DAY = date(2026, 10, 8)
HELD = "PTWO261106C00100000"


def _world() -> FixtureOptionsWorld:
    world = FixtureOptionsWorld(FIXTURES)
    doc = copy.deepcopy(world.doc)
    event = copy.deepcopy(doc["events"][0])
    event.update(
        security_id="PTWO", fiscal_quarter="2026Q3", version=1,
        release_at="2026-10-22T12:00:00+00:00", session="BMO", status="confirmed",
        time_uncertain=False, published_at="2026-09-01T12:00:00+00:00",
        observed_at="2026-09-01T12:00:00+00:00", available_at="2026-09-01T12:00:00+00:00",
    )  # fmt: skip
    doc["events"].append(event)
    doc["quotes"]["PTWO"] = {
        "2026-10-08": [[HELD, "2026-11-06", "C", 100.0, 4.0, 4.04, 10, 10, None, None]]
    }

    def quote(ts: str, bid: float, ask: float) -> list[Any]:
        return [ts, bid, ask, 10, 10]

    doc["intraday"] = {
        # MX11: A passes, B's Largest ITM is 6 cents wide, C's quote is 20 minutes old
        "A_ITM": {"underlying": "ALFA", "quotes": [quote("2026-10-08T11:58:00-04:00", 3.98, 4.02)]},
        "A_OTM": {"underlying": "ALFA", "quotes": [quote("2026-10-08T11:59:00-04:00", 1.20, 1.24)]},
        "B_ITM": {"underlying": "BRVO", "quotes": [quote("2026-10-08T11:59:00-04:00", 3.30, 3.36)]},
        "B_OTM": {"underlying": "BRVO", "quotes": [quote("2026-10-08T11:59:00-04:00", 1.20, 1.24)]},
        "C_ITM": {"underlying": "CHLI", "quotes": [quote("2026-10-08T11:40:00-04:00", 3.98, 4.02)]},
        "C_OTM": {"underlying": "CHLI", "quotes": [quote("2026-10-08T11:40:00-04:00", 1.20, 1.24)]},
        # MX16: the held 100 call at 5.58 / 5.62 (mid 5.60) before the 15:00 check
        HELD: {"underlying": "PTWO", "quotes": [quote("2026-10-08T14:58:00-04:00", 5.58, 5.62)]},
    }  # fmt: skip
    world.doc = doc
    # the capability is read from the doc at construction; this copy gained intraday quotes
    world._caps = replace(world.capabilities, intraday=True)
    return world


CANDIDATES = [
    Candidate("ALFA", "A_ITM", "A_OTM", 6.00, None),
    Candidate("BRVO", "B_ITM", "B_OTM", 6.00, None),
    Candidate("CHLI", "C_ITM", "C_OTM", 6.00, None),
    Candidate("DLTA", "D_ITM", "D_OTM", 6.00, "Spread Wide: Smallest OTM"),
]


@pytest.fixture
def given_candidates(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(options_check, "_candidates", lambda *_a, **_k: list(CANDIDATES))


def _ctx(make_context: Callable[..., Any], world: FixtureOptionsWorld) -> Any:
    ctx = make_context(sources={"options_world": world})
    ctx.clock = lambda: datetime(2026, 10, 8, 20, 0, tzinfo=UTC)
    return ctx


def _check(ctx: Any, at: str, day: date = ENTRY_DAY) -> OptionsCheckTable:
    return options_check.options_check(OptionsCheckParams(at=at, as_of=day), ctx)  # type: ignore[arg-type]


def _position(pid: str, **fields: Any) -> PaperPositionRecord:
    return PaperPositionRecord(
        id=pid, security_id="PTWO", fiscal_quarter="2026Q3", contract_id=HELD, contracts=1,
        entry_session=date(2026, 10, 6), entry_price=4.00, exit_deadline=date(2026, 10, 21),
        actor="jj", **fields,
    )  # fmt: skip


def test_mx10_two_check_times_only(cli: Cli) -> None:
    """Scenario: MX10 Two check times only."""
    bad = cli("options", "check", "--at", "13:00")
    assert bad.exit_code == 2
    assert "12:00" in bad.output and "15:00" in bad.output
    saturday = cli("options", "check", "--at", "15:00", "--as-of", "2026-10-17", "--format", "json")
    assert saturday.exit_code == 0, saturday.output
    doc = json.loads(saturday.stdout)
    assert doc["rows"] == [] and doc["is_session"] is False
    assert any("2026-10-17 is not an NYSE session" in n for n in doc["notes"])
    command = get_command("options.check")
    assert command.route == "/api/v1/options/check"


def test_mx11_enter_skip_and_stale(
    make_context: Callable[..., Any], given_candidates: None
) -> None:
    """Scenario: MX11 Enter, skip and stale (and MX4's entry half: B's live 3.30 / 3.36)."""
    table = _check(_ctx(make_context, _world()), "12:00")
    entries = {r["ticker"]: r for r in table.rows if r["kind"] == "entry"}
    a = entries["ALFA"]
    assert a["action"] == "enter" and a["entry_price"] == pytest.approx(4.00)
    assert a["take_profit"] == pytest.approx(5.50) and a["stop"] == pytest.approx(2.80)
    assert a["ask"] == pytest.approx(4.02) and a["stale"] is None
    assert a["quoted_at"] == "2026-10-08T11:58-04:00" and a["delay_min"] == pytest.approx(2.0)
    b = entries["BRVO"]
    assert (b["action"], b["reason"], b["group"]) == ("skip", "spread_wide", "Largest ITM")
    assert entries["CHLI"]["stale"] == "stale" and entries["CHLI"]["delay_min"] == 20.0
    d = entries["DLTA"]  # failed the gate at the scan already
    assert (d["action"], d["reason"]) == ("skip", "spread_wide")
    assert table.parameters["scan_date"] == "2026-10-07"


def test_mx11_stdout_is_identical_at_every_log_level(
    cli: Cli, monkeypatch: pytest.MonkeyPatch, given_candidates: None
) -> None:
    world = _world()
    monkeypatch.setattr(context_module.Context, "_options_world", lambda self: world)
    args = ("options", "check", "--at", "12:00", "--as-of", "2026-10-08", "--format", "json")
    quiet = cli("--log-level", "ERROR", *args)
    loud = cli("--log-level", "DEBUG", *args)
    assert quiet.exit_code == 0 and loud.exit_code == 0, loud.output
    assert quiet.stdout == loud.stdout
    assert "options.stale_quotes" in loud.stderr  # one WARNING names the stale quote


def test_mx8_no_projected_profit_at_entry(
    make_context: Callable[..., Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Scenario: MX8 No projected profit (the check half): target 3.90, mid 4.00."""
    low = [Candidate("ALFA", "A_ITM", "A_OTM", 3.90, None)]
    monkeypatch.setattr(options_check, "_candidates", lambda *_a, **_k: low)
    [row] = _check(_ctx(make_context, _world()), "12:00").rows
    assert (row["action"], row["reason"]) == ("skip", "no_projected_profit")
    assert row["take_profit"] is None and row["stop"] is None


def test_mx16_saved_levels_drive_the_decision(
    make_context: Callable[..., Any], given_candidates: None
) -> None:
    """Scenario: MX16 Saved levels drive the decision: recorded at 4.00 with target 6.00,
    a 5.60 mid at the 15:00 check is at or above the 5.50 take-profit."""
    ctx = _ctx(make_context, _world())
    repo = ctx.storage.paper_positions
    repo.record(_position("managed", target_price=6.00, strategy="max-itm-call"))
    repo.record(_position("old"))  # recorded before 0031: no target, no strategy
    before = {p.id: p for p in repo.list()}
    table = _check(ctx, "15:00")
    exits = {r["position"]: r for r in table.rows if r["kind"] == "exit"}
    assert exits["managed"]["action"] == "take_profit"
    assert exits["managed"]["mid"] == pytest.approx(5.60)
    assert exits["managed"]["take_profit"] == pytest.approx(5.50)
    assert exits["old"]["action"] == "not_managed"
    assert exits["old"]["reason"] == "recorded before 0031"
    assert not [r for r in table.rows if r["kind"] == "entry"]  # 15:00 decides exits only
    assert {p.id: p for p in repo.list()} == before  # the check changed nothing


def test_mx9_time_exit_on_s_minus_1(
    make_context: Callable[..., Any], given_candidates: None
) -> None:
    """Scenario: MX9, the check half: BO 2026-10-22, so S-1 is 2026-10-21; at its 15:00 check
    a held call between its levels exits on time, and at 12:00 it holds."""
    world = _world()
    world.doc["quotes"]["PTWO"]["2026-10-21"] = world.doc["quotes"]["PTWO"]["2026-10-08"]
    world.doc["intraday"][HELD]["quotes"] = [["2026-10-21T11:55:00-04:00", 4.38, 4.42, 10, 10]]
    ctx = _ctx(make_context, world)
    ctx.storage.paper_positions.record(
        _position("held", target_price=6.00, strategy="max-itm-call")
    )
    noon = _check(ctx, "12:00", date(2026, 10, 21))
    assert [r["action"] for r in noon.rows if r["kind"] == "exit"] == ["hold"]
    close = _check(ctx, "15:00", date(2026, 10, 21))
    assert [r["action"] for r in close.rows if r["kind"] == "exit"] == ["time_exit"]
