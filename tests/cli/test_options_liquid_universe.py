"""``sobres options liquid-universe`` (0031 MX12) over a tiny synthetic world written here.

On 2026-10-14 the earliest standard monthly expiry 10 or more sessions out is Friday
2026-11-20 (the third Friday; 2026-10-16 is only 2 sessions out). Every name closes at 100.00
with calls at 95 and 105 on that expiry:

- AAA: 95 call 6.00 / 6.05 and 105 call 1.00 / 1.05, both exactly $0.05 wide: passes.
- BBB: the 105 call is 1.00 / 1.07, $0.07 wide: ``spread_wide``.
- CCC: only the 2026-10-23 and 2026-10-30 weeklies are listed: ``no_expiry``.
- DDD (resume test only): like AAA.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from sobres.cli.commands.options_liquid_universe import (
    OptionsLiquidUniverseParams,
    liquid_universe,
)
from sobres.core.errors import ProviderError, UsageError
from sobres.data.options.base import RequestBudget
from sobres.data.options.fixture import FixtureOptionsWorld

RUN = date(2026, 10, 14)
MONTHLY = "2026-11-20"


def _calls(ticker: str, expiry: str, itm: tuple[float, float], otm: tuple[float, float]) -> list:
    tag = expiry[2:4] + expiry[5:7] + expiry[8:10]
    return [
        [f"{ticker}{tag}C00095000", expiry, "C", 95.0, *itm, 10, 10, None, None],
        [f"{ticker}{tag}C00105000", expiry, "C", 105.0, *otm, 10, 10, None, None],
    ]


def _world(root: Path, names: tuple[str, ...]) -> FixtureOptionsWorld:
    rows = {
        "AAA": _calls("AAA", MONTHLY, (6.00, 6.05), (1.00, 1.05)),
        "BBB": _calls("BBB", MONTHLY, (6.00, 6.05), (1.00, 1.07)),
        "CCC": _calls("CCC", "2026-10-23", (6.00, 6.05), (1.00, 1.05))
        + _calls("CCC", "2026-10-30", (6.00, 6.05), (1.00, 1.05)),
        "DDD": _calls("DDD", MONTHLY, (6.00, 6.05), (1.00, 1.05)),
    }
    doc = {
        "synthetic": True,
        "note": "synthetic test world (0031 MX12)",
        "seed": 0,
        "members": [
            {"security_id": n, "sector": "Industrials", "market_cap": 5e9, "us_listed": True}
            for n in names
        ],
        "events": [],
        "closes": {n: [["2026-10-13", 99.0], ["2026-10-14", 100.0]] for n in names},
        "quotes": {n: {"2026-10-14": rows[n]} for n in names},
    }
    (root / "options").mkdir(parents=True, exist_ok=True)
    (root / "options" / "world.json").write_text(json.dumps(doc), encoding="utf-8")
    return FixtureOptionsWorld(root)


def _run(ctx: Any, out: Path, **params: Any) -> Any:
    return liquid_universe(OptionsLiquidUniverseParams(out=out, as_of=RUN, **params), ctx)


def test_mx12_liquidity_scan(make_context: Callable[..., Any], tmp_path: Path) -> None:
    """Scenario: MX12 Liquidity scan."""
    world = _world(tmp_path / "w", ("AAA", "BBB", "CCC"))
    ctx = make_context(sources={"options_world": world})
    table = _run(ctx, tmp_path / "out")
    doc = json.loads((tmp_path / "out" / "2026-10-14.json").read_text(encoding="utf-8"))
    assert doc["tickers"] == ["AAA"]
    assert doc["failures"] == {"no_expiry": 1, "spread_wide": 1}
    assert doc["failed"] == {"BBB": "spread_wide", "CCC": "no_expiry"}
    assert doc["date"] == "2026-10-14" and "standard monthly" in doc["expiry_rule"]
    by = {r["ticker"]: r for r in table.rows}
    assert by["AAA"]["expiry"] == MONTHLY and by["BBB"]["expiry"] == MONTHLY
    assert (by["AAA"]["itm_strike"], by["AAA"]["otm_strike"]) == (95.0, 105.0)
    assert table.passing == 1 and any("today's spreads" in n for n in table.notes)
    with pytest.raises(UsageError, match="exists"):
        _run(ctx, tmp_path / "out")


def test_mx12_a_stopped_run_resumes_without_rereading(
    make_context: Callable[..., Any], tmp_path: Path
) -> None:
    """Scenario: MX12, the resume half: a budget of four quote requests covers AAA and BBB
    (two each) and CCC (none), then stops at DDD; the rerun reads only DDD's quotes."""
    world = _world(tmp_path / "w", ("AAA", "BBB", "CCC", "DDD"))
    ctx = make_context(sources={"options_world": world})
    ctx.request_budget = lambda: RequestBudget(limit=4)
    with pytest.raises(ProviderError, match="resumes from"):
        _run(ctx, tmp_path / "out")
    assert (tmp_path / "out" / "2026-10-14.checkpoint.json").exists()
    assert not (tmp_path / "out" / "2026-10-14.json").exists()
    world.quote_calls.clear()
    ctx.request_budget = lambda: RequestBudget()
    table = _run(ctx, tmp_path / "out")
    assert [call[0][:3] for call in world.quote_calls] == ["DDD"]
    assert table.passing == 2
    assert not (tmp_path / "out" / "2026-10-14.checkpoint.json").exists()
