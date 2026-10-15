"""``sobres options check``: the 12:00 and 15:00 ET exit checks (0031 MX10, MX11, MX16, MX9).

Entries are the scan report's, at its close (D13); ``tests/cli/test_options_scan_report.py``
owns them. The quotes here are a synthetic intraday section added to a copy of the bundled
synthetic world (``tests/fixtures/options/world.json``), so every price in a decision is
visible. PTWO reports before the open on Thursday 2026-10-22, so its report and entry are
the 2026-10-07 close (T-11) and its time exit is 15:00 on 2026-10-21 (S-1).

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
from sobres.cli.commands.options_check import OptionsCheckParams, OptionsCheckTable
from sobres.data.options.fixture import FixtureOptionsWorld
from sobres.data.storage.base import PaperPositionRecord
from sobres.registry import get_command
from tests.conftest import FIXTURES

Cli = Callable[..., Any]
CHECK_DAY = date(2026, 10, 8)
HELD = "PTWO261106C00100000"


def _quote(ts: str, bid: float, ask: float) -> list[Any]:
    return [ts, bid, ask, 10, 10]


def _world(*intraday: list[Any]) -> FixtureOptionsWorld:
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
    row = [HELD, "2026-11-06", "C", 100.0, 4.0, 4.04, 10, 10, None, None]
    doc["quotes"]["PTWO"] = {d: [row] for d in ("2026-10-07", "2026-10-08", "2026-10-21")}
    doc["intraday"] = {HELD: {"underlying": "PTWO", "quotes": list(intraday)}}
    world.doc = doc
    # the capability is read from the doc at construction; this copy gained intraday quotes
    world._caps = replace(world.capabilities, intraday=True)
    return world


def _ctx(make_context: Callable[..., Any], world: FixtureOptionsWorld) -> Any:
    ctx = make_context(sources={"options_world": world})
    ctx.clock = lambda: datetime(2026, 10, 8, 20, 0, tzinfo=UTC)
    return ctx


def _check(ctx: Any, at: str, day: date = CHECK_DAY) -> OptionsCheckTable:
    return options_check.options_check(OptionsCheckParams(at=at, as_of=day), ctx)  # type: ignore[arg-type]


def _position(pid: str, **fields: Any) -> PaperPositionRecord:
    return PaperPositionRecord(
        id=pid, security_id="PTWO", fiscal_quarter="2026Q3", contract_id=HELD, contracts=1,
        entry_session=date(2026, 10, 7), entry_price=4.00, exit_deadline=date(2026, 10, 21),
        actor="jj", **fields,
    )  # fmt: skip


def _managed(pid: str = "managed") -> PaperPositionRecord:
    return _position(pid, target_price=6.00, strategy="max-itm-call")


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


def test_mx11_stale_quotes_are_labelled(make_context: Callable[..., Any]) -> None:
    """Scenario: MX11 Quote age and the stale label: a quote stamped 11:40 is 20 minutes old
    at the 12:00 check (stale); one stamped 11:58 is 2 minutes old (not stale)."""
    old = _ctx(make_context, _world(_quote("2026-10-08T11:40:00-04:00", 4.28, 4.32)))
    old.storage.paper_positions.record(_managed())
    [row] = _check(old, "12:00").rows
    assert row["quoted_at"] == "2026-10-08T11:40-04:00" and row["age_min"] == 20.0
    assert row["stale"] == "stale" and row["action"] == "hold"
    fresh = _ctx(make_context, _world(_quote("2026-10-08T11:58:00-04:00", 4.28, 4.32)))
    rows = {r["position"]: r for r in _check(fresh, "12:00").rows}  # the same database
    assert rows["managed"]["age_min"] == pytest.approx(2.0) and rows["managed"]["stale"] is None


def test_mx11_stdout_is_identical_at_every_log_level(
    cli: Cli, monkeypatch: pytest.MonkeyPatch
) -> None:
    world = _world(_quote("2026-10-08T11:40:00-04:00", 4.28, 4.32))
    monkeypatch.setattr(context_module.Context, "_options_world", lambda self: world)
    recorded = cli(
        "options", "position", "record", "PTWO", "--quarter", "2026Q3", "--contract", HELD,
        "--contracts", "1", "--entry", "2026-10-07", "--entry-price", "4.00",
        "--exit-by", "2026-10-21", "--target-price", "6.00", "--format", "json",
    )  # fmt: skip
    assert recorded.exit_code == 0, recorded.output
    args = ("options", "check", "--at", "12:00", "--as-of", "2026-10-08", "--format", "json")
    quiet = cli("--log-level", "ERROR", *args)
    loud = cli("--log-level", "DEBUG", *args)
    assert quiet.exit_code == 0 and loud.exit_code == 0, loud.output
    assert quiet.stdout == loud.stdout
    assert "options.stale_quotes" in loud.stderr  # one WARNING names the stale quote


def test_mx16_saved_levels_drive_the_decision(make_context: Callable[..., Any]) -> None:
    """Scenario: MX16 Saved levels drive the decision: recorded at 4.00 with target 6.00,
    a 5.60 mid at the 15:00 check is at or above the 5.50 take-profit."""
    ctx = _ctx(make_context, _world(_quote("2026-10-08T14:58:00-04:00", 5.58, 5.62)))
    repo = ctx.storage.paper_positions
    repo.record(_managed())
    repo.record(_position("old"))  # recorded before 0031: no target, no strategy
    before = {p.id: p for p in repo.list()}
    rows = {r["position"]: r for r in _check(ctx, "15:00").rows}
    assert rows["managed"]["action"] == "take_profit"
    assert rows["managed"]["mid"] == pytest.approx(5.60)
    assert rows["managed"]["take_profit"] == pytest.approx(5.50)
    assert rows["old"]["action"] == "not_managed"
    assert rows["old"]["reason"] == "recorded before 0031"
    assert {p.id: p for p in repo.list()} == before  # the check changed nothing


def test_mx9_time_exit_on_s_minus_1(make_context: Callable[..., Any]) -> None:
    """Scenario: MX9, the check half: BO 2026-10-22, so S-1 is 2026-10-21; at its 15:00 check
    a held call between its levels exits on time, and at 12:00 it holds."""
    ctx = _ctx(make_context, _world(_quote("2026-10-21T11:55:00-04:00", 4.38, 4.42)))
    ctx.storage.paper_positions.record(_managed("held"))
    assert [r["action"] for r in _check(ctx, "12:00", date(2026, 10, 21)).rows] == ["hold"]
    assert [r["action"] for r in _check(ctx, "15:00", date(2026, 10, 21)).rows] == ["time_exit"]
