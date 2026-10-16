"""Invariants that must hold for every registered command — enumerated, not sampled.

Scenarios: Enumerated, not sampled; Required invariants; Instrumentation does
not change results; Machine output stays parseable; stdout is results only.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from typing import Any

import pytest

from sobres.registry import all_commands
from tests.conftest import SENTINEL_KEY

# One runnable, offline invocation per command. A new command must add an entry
# here or ``test_every_command_has_a_sample`` fails.
BT_ADD = ["backtest", "strategy", "add", "strategies/bracket-call-v1.toml"]
BT_RUN = [
    "backtest", "run", "bracket-call-v1", "--start", "2025-06-01", "--end", "2026-09-30",
    "--index", "all", "--tickers", "ALFA", "BRVO", "--holdout-seasons", "1", "--min-trades", "1",
    "--resamples", "100", "--workers", "1",
    "--data-mode", "retrospective", "--sample-per-quarter", "0", "--max-requests", "100000",
]  # fmt: skip
SAMPLE_ARGS: dict[str, list[str]] = {
    "backtest.strategy.add": ["backtest", "strategy", "add", "strategies/bracket-call-v1.toml"],
    "backtest.strategy.list": ["backtest", "strategy", "list"],
    "backtest.strategy.show": ["backtest", "strategy", "show", "bracket-call-v1"],
    "backtest.strategy.retire": ["backtest", "strategy", "retire", "bracket-call-v1"],
    "backtest.run": [*BT_RUN],
    "backtest.runs": ["backtest", "runs"],
    "backtest.report": ["backtest", "report", "{bt_run}"],
    "backtest.sample_size": ["backtest", "sample-size", "{bt_run}"],
    "backtest.trades": ["backtest", "trades", "{bt_run}"],
    "backtest.holdout": ["backtest", "holdout", "{bt_run}", "--trial", "0"],
    "analyze.factors": [
        "analyze",
        "factors",
        "AAPL",
        "--start",
        "2015-01-01",
        "--end",
        "2024-12-31",
        "--fill",
        "drop",
    ],
    "analyze.stock": [
        "analyze",
        "stock",
        "AAPL",
        "--start",
        "2020-01-01",
        "--end",
        "2024-12-31",
        "--fill",
        "drop",
    ],
    "cache.clear": ["cache", "clear", "--yes"],
    "cache.info": ["cache", "info"],
    "commands": ["commands"],
    "config.path": ["config", "path"],
    "config.set": ["config", "set", "log_level", "WARNING"],
    "config.show": ["config", "show"],
    "config.unset": ["config", "unset", "log_level"],
    "data.factors": [
        "data",
        "factors",
        "--model",
        "ff3",
        "--start",
        "2020-01-01",
        "--end",
        "2020-06-30",
    ],
    "data.fx": ["data", "fx", "EURUSD", "--start", "2020-01-01", "--end", "2020-01-31"],
    "data.macro": ["data", "macro", "DGS10", "--start", "2020-01-01", "--end", "2020-01-31"],
    "data.prices": [
        "data",
        "prices",
        "AAPL",
        "MSFT",
        "--start",
        "2020-01-01",
        "--end",
        "2020-01-31",
    ],
    "db.export": ["db", "export", "--to", "{tmp}/export.sqlite"],
    "db.info": ["db", "info"],
    "db.repair": ["db", "repair"],
    "deploy.check": ["deploy", "check", "--offline", "--host", "127.0.0.1"],
    "deploy.compose": ["deploy", "compose"],
    "deploy.env": ["deploy", "env"],
    "deploy.health": ["deploy", "health", "--port", "8799"],
    "doctor": ["doctor", "--offline"],
    "econ.diagnose": [
        "econ",
        "diagnose",
        "DEXUSEU",
        "--start",
        "2020-01-01",
        "--end",
        "2024-12-31",
    ],
    "econ.evaluate": [
        "econ",
        "evaluate",
        "ticker:AAPL",
        "--models",
        "var",
        "--horizon",
        "20",
        "--draws",
        "100",
        "--refits",
        "5",
        "--start",
        "2015-01-01",
        "--end",
        "2024-12-31",
    ],
    "econ.forecast": [
        "econ",
        "forecast",
        "ticker:AAPL",
        "--horizon",
        "5",
        "--draws",
        "100",
        "--refits",
        "5",
        "--start",
        "2015-01-01",
        "--end",
        "2024-12-31",
    ],
    "econ.regress": [
        "econ",
        "regress",
        "--y",
        "AAPL",
        "--x",
        "MSFT",
        "DGS10",
        "--start",
        "2020-01-01",
        "--end",
        "2024-12-31",
    ],
    "econ.volatility": [
        "econ",
        "volatility",
        "AAPL",
        "--horizon",
        "5",
        "--simulations",
        "100",
        "--seed",
        "1",
        "--start",
        "2022-01-01",
        "--end",
        "2024-12-31",
    ],
    "fx.attribution": [
        "fx",
        "attribution",
        "--tickers",
        "AAPL",
        "VOD.L",
        "--base",
        "USD",
        "--start",
        "2020-01-01",
        "--end",
        "2024-12-31",
        "--fill",
        "drop",
    ],
    "fx.convert": ["fx", "convert", "1000", "--from", "USD", "--to", "GBP", "--on", "2024-06-03"],
    "fx.hedge": [
        "fx",
        "hedge",
        "--tickers",
        "AAPL",
        "VOD.L",
        "--base",
        "USD",
        "--start",
        "2020-01-01",
        "--end",
        "2024-12-31",
        "--fill",
        "drop",
    ],
    "fx.rates": ["fx", "rates", "EURUSD", "GBPUSD", "--start", "2024-01-01", "--end", "2024-03-31"],
    "init": ["init", "--non-interactive", "--offline"],
    "open": ["open", "--print-url", "--port", "8797"],
    "optimize.backtest": [
        "optimize",
        "backtest",
        "--tickers",
        "AAPL",
        "MSFT",
        "JNJ",
        "--start",
        "2018-01-01",
        "--end",
        "2019-12-31",
        "--fill",
        "ffill",
        "--lookback",
        "6m",
        "--rebalance",
        "quarterly",
    ],
    "optimize.frontier": [
        "optimize",
        "frontier",
        "--tickers",
        "AAPL",
        "MSFT",
        "JNJ",
        "--start",
        "2019-01-01",
        "--end",
        "2019-12-31",
        "--fill",
        "ffill",
        "--points",
        "5",
    ],
    "optimize.markowitz": [
        "optimize",
        "markowitz",
        "--tickers",
        "AAPL",
        "MSFT",
        "JNJ",
        "--start",
        "2019-01-01",
        "--end",
        "2019-12-31",
        "--fill",
        "ffill",
    ],
    "optimize.risk": [
        "optimize",
        "risk",
        "--tickers",
        "AAPL",
        "MSFT",
        "--weights",
        "0.6",
        "0.4",
        "--start",
        "2019-01-01",
        "--end",
        "2019-12-31",
        "--fill",
        "ffill",
    ],
    "options.backtest": ["options", "backtest", "--end", "2026-09-01"],
    "options.calendar": ["options", "calendar", "--from", "2026-05-01", "--to", "2026-08-31"],
    "options.hedge_sector": ["options", "hedge-sector", "--as-of", "2024-12-31"],
    "options.iv": ["options", "iv", "ALFA", "--lookback", "30", "--as-of", "2026-08-04"],
    "options.models": ["options", "models"],
    "options.position.close": [
        "options",
        "position",
        "close",
        "pos-sample",
        "--exit",
        "2026-09-14",
        "--exit-price",
        "4.20",
        "--actor",
        "tester",
    ],
    "options.position.list": ["options", "position", "list", "--as-of", "2026-09-10"],
    "options.position.tracker": ["options", "position", "tracker", "--as-of", "2026-07-28"],
    # a Saturday: the check says it is not a session before reading any quote (0031 MX10)
    "options.check": ["options", "check", "--at", "15:00", "--as-of", "2026-07-25"],
    "options.liquid_universe": [
        "options",
        "liquid-universe",
        "--as-of",
        "2026-07-28",
        "--out",
        "{tmp}",
        "--overwrite",
    ],
    "options.position.record": [
        "options",
        "position",
        "record",
        "ALFA",
        "--quarter",
        "2026Q2",
        "--contract",
        "ALFA260918C00105000",
        "--contracts",
        "2",
        "--entry",
        "2026-09-01",
        "--entry-price",
        "3.10",
        "--exit-by",
        "2026-09-15",
        "--actor",
        "tester",
    ],
    "options.evaluate": [
        "options",
        "evaluate",
        "1",
        "--min-heldout-n",
        "1",
        "--min-heldout-mean",
        "-1",
        "--reason",
        "sample",
        "--actor",
        "tester",
    ],
    "options.publish": ["options", "publish", "--as-of", "2026-07-24"],
    "options.promote": [
        "options",
        "promote",
        "1",
        "--reason",
        "sample",
        "--actor",
        "tester",
    ],
    "options.ramp": ["options", "ramp", "ALFA", "--as-of", "2026-09-01"],
    "options.recommendations": ["options", "recommendations", "--history"],
    "options.scan": ["options", "scan", "--as-of", "2026-07-24"],
    "options.scan_report": ["options", "scan-report", "--as-of", "2026-07-28"],
    "options.score": ["options", "score", "--end", "2026-09-01"],
    "options.sweep": ["options", "sweep", "--end", "2026-09-01", "--resamples", "50"],
    "options.threshold.set": [
        "options",
        "threshold",
        "set",
        "0.65",
        "--reason",
        "sample",
        "--actor",
        "tester",
    ],
    "options.universe": ["options", "universe", "--as-of", "2026-05-01"],
    "plan.car": [
        "plan",
        "car",
        "--price",
        "45000",
        "--by",
        "2027-01-01",
        "--simulate",
        "200",
        "--seed",
        "1",
    ],
    "plan.education": [
        "plan",
        "education",
        "--annual-cost",
        "35000",
        "--years",
        "4",
        "--starting",
        "2038",
        "--simulate",
        "200",
        "--seed",
        "1",
        "--seed",
        "1",
    ],
    "plan.goal": [
        "plan",
        "goal",
        "--target",
        "250000",
        "--by",
        "2032-01-01",
        "--monthly",
        "1500",
        "--simulate",
        "200",
        "--seed",
        "1",
        "--seed",
        "1",
    ],
    "plan.house": [
        "plan",
        "house",
        "--price",
        "950000",
        "--down-pct",
        "0.2",
        "--by",
        "2029-06-01",
        "--monthly",
        "3000",
        "--simulate",
        "200",
        "--seed",
        "1",
        "--seed",
        "1",
    ],
    "plan.retire": [
        "plan",
        "retire",
        "--income",
        "200000",
        "--expenses",
        "90000",
        "--portfolio",
        "400000",
        "--simulate",
        "200",
        "--seed",
        "1",
        "--seed",
        "1",
    ],
    "ppp.adjust_goal": [
        "ppp",
        "adjust-goal",
        "--target",
        "2100000",
        "--to",
        "PRT",
        "--on",
        "2024-06-03",
    ],
    "ppp.compare": [
        "ppp",
        "compare",
        "--base",
        "USD",
        "--vs",
        "EUR",
        "GBP",
        "JPY",
        "--on",
        "2024-06-03",
    ],
    "ppp.reer": ["ppp", "reer", "USA", "GBR", "--start", "2020-01-01", "--end", "2024-12-31"],
    "ppp.relative": ["ppp", "relative", "USDGBP", "--anchor", "2016-01-04", "--end", "2024-12-31"],
    "portfolio.delete": ["portfolio", "delete", "core", "--yes"],
    "portfolio.list": ["portfolio", "list"],
    "portfolio.save": ["portfolio", "save", "core", "--tickers", "AAPL", "MSFT", "--force"],
    "portfolio.show": ["portfolio", "show", "core"],
    "run.delete": ["run", "delete", "{run}", "--yes"],
    "run.diff": ["run", "diff", "{run}", "{run}"],
    "run.list": ["run", "list"],
    "run.show": ["run", "show", "{run}"],
    "serve": ["serve", "--port", "8798"],
    "serve.token.rotate": ["serve", "token", "rotate"],
    "trade.close": ["trade", "close", "AAPL", "--quantity", "1", "--yes"],
    "trade.execute": ["trade", "execute", "core", "--budget", "1000", "--plan", "{plan}", "--yes"],
    "trade.history": ["trade", "history"],
    "trade.orders": ["trade", "orders"],
    "trade.order": [
        "trade",
        "order",
        "AAPL",
        "--side",
        "buy",
        "--qty",
        "1",
        "--limit-price",
        "99",
        "--yes",
    ],
    "trade.open_orders": ["trade", "open-orders"],
    "trade.replace": ["trade", "replace", "{open_order}", "--limit-price", "98", "--yes"],
    "trade.cancel": ["trade", "cancel", "{open_order}", "--yes"],
    "trade.positions": ["trade", "positions"],
    "trade.preview": ["trade", "preview", "core", "--budget", "1000"],
    "trade.status": ["trade", "status"],
    "uninstall": ["uninstall", "--dry-run"],
    "update": ["update", "--check"],
    "upgrade": ["upgrade", "--check"],
    "watchlist.add": ["watchlist", "add", "tech", "NVDA", "AMD"],
    "watchlist.delete": ["watchlist", "delete", "tech", "--yes"],
    "watchlist.list": ["watchlist", "list"],
    "watchlist.remove": ["watchlist", "remove", "tech", "AMD"],
    "watchlist.show": ["watchlist", "show", "tech"],
}
# Commands whose sample needs state that an earlier command creates.
PREPARE: dict[str, list[list[str]]] = {
    **{
        name: [BT_ADD]
        for name in (
            "backtest.strategy.show",
            "backtest.strategy.retire",
            "backtest.run",
            "backtest.runs",
            "backtest.report",
            "backtest.sample_size",
            "backtest.trades",
            "backtest.holdout",
        )
    },
    "options.threshold.set": [["options", "score", "--end", "2026-09-01"]],
    "options.evaluate": [["options", "sweep", "--end", "2026-09-01", "--resamples", "50"]],
    "cache.clear": [["data", "prices", "AAPL", "--start", "2020-01-01", "--end", "2020-01-31"]],
    "watchlist.add": [["watchlist", "delete", "tech", "--yes"]],
    "portfolio.show": [["portfolio", "save", "core", "--tickers", "AAPL", "MSFT", "--force"]],
    "portfolio.delete": [["portfolio", "save", "core", "--tickers", "AAPL", "MSFT", "--force"]],
    "watchlist.show": [["watchlist", "add", "tech", "NVDA"]],
    "watchlist.remove": [["watchlist", "add", "tech", "NVDA", "AMD"]],
    "watchlist.delete": [["watchlist", "add", "tech", "NVDA"]],
    "run.show": [["portfolio", "save", "core", "--tickers", "AAPL", "MSFT", "--force"]],
    "run.diff": [["portfolio", "save", "core", "--tickers", "AAPL", "MSFT", "--force"]],
    "run.delete": [["portfolio", "save", "core", "--tickers", "AAPL", "MSFT", "--force"]],
    "trade.preview": [
        [
            "portfolio",
            "save",
            "core",
            "--tickers",
            "AAPL",
            "MSFT",
            "--weights",
            "0.6",
            "0.4",
            "--force",
        ]
    ],
    # Flatten first so every run submits the same 6/8 plan (the first closes just fail).
    "trade.execute": [
        [
            "portfolio",
            "save",
            "core",
            "--tickers",
            "AAPL",
            "MSFT",
            "--weights",
            "0.6",
            "0.4",
            "--force",
        ],
        ["trade", "close", "AAPL", "--yes"],
        ["trade", "close", "MSFT", "--yes"],
    ],
    "trade.close": [
        [
            "portfolio",
            "save",
            "core",
            "--tickers",
            "AAPL",
            "MSFT",
            "--weights",
            "0.6",
            "0.4",
            "--force",
        ],
        ["trade", "execute", "core", "--budget", "1000", "--plan", "{plan}", "--yes"],
    ],
}
# A resting limit buy (AAPL marks 100) for the commands that act on an open order.
# open-orders gets none: repeated runs on one database would each add one.
for _name in ("trade.replace", "trade.cancel"):
    PREPARE[_name] = [
        [
            "trade",
            "order",
            "AAPL",
            "--side",
            "buy",
            "--qty",
            "1",
            "--limit-price",
            "99",
            "--yes",
        ]
    ]
PLAN_SAMPLE = ["trade", "preview", "core", "--budget", "1000", "--format", "json"]
RUN_SAMPLE = [
    "optimize",
    "risk",
    "--tickers",
    "AAPL",
    "MSFT",
    "--weights",
    "0.6",
    "0.4",
    "--start",
    "2019-01-01",
    "--end",
    "2019-06-30",
    "--fill",
    "ffill",
    "--save-run",
    "--format",
    "json",
]
ENV = {"SOBRES_FRED_API_KEY": SENTINEL_KEY}


def test_every_command_has_a_sample() -> None:
    assert {c.name for c in all_commands()} == set(SAMPLE_ARGS)


def _with_plan(args: list[str], cli: Callable[..., Any]) -> list[str]:
    """``{plan}`` is the hash of a fresh preview: it changes whenever the account does."""
    if not any("{plan}" in a for a in args):
        return list(args)
    out = cli(*PLAN_SAMPLE, env_extra=ENV)
    plan = json.loads(out.stdout)["plan_hash"]
    return [a.replace("{plan}", plan) for a in args]


def _seed_owner_state(name: str, tmp_path: Any) -> None:
    """Fresh database holding what only the storage port can write: an evaluated version
    with passing evidence (promote) or an open paper position (close).

    Starting from an empty file each time keeps version 1 and the position id fixed, so
    repeated runs of the same sample stay comparable.
    """
    import datetime as dt

    from sobres.data.storage.base import (
        ModelVersionRecord,
        OpenOptions,
        PaperPositionRecord,
        open_storage,
    )

    db = tmp_path / "data" / "sobres.db"
    for suffix in ("", "-wal", "-shm"):
        db.with_name(db.name + suffix).unlink(missing_ok=True)
    db.parent.mkdir(parents=True, exist_ok=True)
    store = open_storage(f"sqlite:///{db.as_posix()}", OpenOptions())
    try:
        if name == "options.promote":
            store.models.save(ModelVersionRecord("strategy", "pre-earnings-long-call", 1, {"v": 1}))
            store.models.set_state(
                "strategy", "pre-earnings-long-call", 1, "evaluated", {"passed": True}
            )
        elif name == "options.position.close":
            store.paper_positions.record(
                PaperPositionRecord(
                    "pos-sample", "ALFA", "2026Q2", "ALFA260918C00105000", 2,
                    dt.date(2026, 9, 1), 3.10, dt.date(2026, 9, 15), actor="tester",
                )
            )  # fmt: skip
    finally:
        store.close()


def _prepare(name: str, cli: Callable[..., Any], tmp_path: Any) -> list[str]:
    """Run the state-setting commands a sample needs; return the sample with ids filled in."""
    if name in ("options.promote", "options.position.close", "options.publish"):
        _seed_owner_state(name, tmp_path)
    for prep in PREPARE.get(name, []):
        cli(*_with_plan(prep, cli), env_extra=ENV)
    args = _with_plan(list(SAMPLE_ARGS[name]), cli)
    if name == "backtest.run":
        args += ["--out", str(tmp_path / "backtest")]
    if any("{open_order}" in a for a in args):
        out = cli("trade", "open-orders", "--format", "json", env_extra=ENV)
        newest = json.loads(out.stdout)["rows"][-1]["order_id"]
        args = [a.replace("{open_order}", newest) for a in args]
    if any("{run}" in a for a in args):
        out = cli(*RUN_SAMPLE, env_extra=ENV)
        run_id = out.stderr.split("saved run ")[1].split(" ")[0]
        args = [a.replace("{run}", run_id) for a in args]
    if any("{bt_run}" in a for a in args):
        out = cli(*BT_RUN, "--out", str(tmp_path / "backtest"), "--format", "json", env_extra=ENV)
        assert out.exit_code == 0, out.stderr
        bt_run = json.loads(out.stdout)["run_id"]
        args = [a.replace("{bt_run}", bt_run) for a in args]
    if any("{tmp}" in a for a in args):
        target = tmp_path / "exports"
        if target.exists():
            for stale in target.glob("*"):
                stale.unlink()
        args = [a.replace("{tmp}", str(target)) for a in args]
    return args


@pytest.fixture(autouse=True)
def _no_pypi(monkeypatch: pytest.MonkeyPatch, tmp_path: Any) -> None:
    from sobres import doctor as doc
    from sobres.cli.commands import serve as serve_mod

    monkeypatch.setattr(doc, "latest_release", lambda: None)
    # `serve`/`open` never bind a real socket here: the server is a stand-in that
    # reports ready immediately, and the browser launch is recorded, not run.
    import threading

    def fake_run_server(
        host: str, port: int, ctx: Any, *, ready: threading.Event | None = None
    ) -> None:
        if ready is not None:
            ready.set()

    monkeypatch.setattr(serve_mod, "run_server", fake_run_server)
    monkeypatch.setattr(serve_mod, "probe", lambda url, timeout=1.0: None)
    monkeypatch.setattr(serve_mod.webbrowser, "open", lambda url: False)
    # `deploy health` asks a running server; here one answers "ready" without a socket.
    from sobres.cli.commands import deploy as deploy_mod

    class _Ready:
        def json(self) -> dict[str, Any]:
            return {"app": "sobres", "ready": True, "version": "test", "checks": {}}

    monkeypatch.setattr(deploy_mod.httpx, "get", lambda url, timeout: _Ready())


VOLATILE_KEYS = {
    "requests",  # provider attempts differ with warm caches, including quarter checkpoints
    "trial_id",  # reservation identity, not candidate parameters
    "run_id",
    "report_path",
    "report_sha256",
    "intent_id",
    "event_id",
    "artifact",
    "plan_hash",
    "order_id",
    "broker_order_id",
    "quotes_as_of",
    "next_step",
    "filled_at",
    "submitted_at",
    "fetched_at",
    "updated_at",
    "created_at",
    "elapsed",
    "changed",
    "cache",
    "id",
    "a",
    "b",
    "run",
}
STATEFUL = {
    "backtest.run",
    "backtest.holdout",
    "backtest.strategy.retire",
    "trade.close",
    "trade.execute",
    "trade.status",
    "trade.history",
    "trade.orders",
    "trade.positions",
    "trade.order",
    "trade.open_orders",
    "trade.replace",
    "trade.cancel",
    "cache.clear",
    "db.export",
    "db.repair",
    "portfolio.delete",
    "portfolio.save",
    "options.position.close",
    "options.position.record",
    "options.promote",
    "options.evaluate",
    "options.publish",
    "run.delete",
    "run.diff",
    "run.list",
    "run.show",
    "watchlist.add",
    "watchlist.delete",
    "watchlist.remove",
}
VOLATILE_ROWS = {"size_bytes", "oldest_entry_age_days"}


def _canon(value: Any) -> Any:
    """Drop what legitimately changes between runs: timestamps, cache state, sizes."""
    if isinstance(value, dict):
        return {k: _canon(v) for k, v in value.items() if k not in VOLATILE_KEYS}
    if isinstance(value, list):
        return [
            _canon(v)
            for v in value
            if not (
                isinstance(v, dict)
                and (
                    v.get("metric", v.get("item")) in VOLATILE_ROWS
                    or str(v.get("key", "")).startswith("otel_")
                    or str(v.get("name", v.get("check", ""))).startswith("setting:otel_")
                    or v.get("name", v.get("check")) in {"cache", "disk-space"}
                )
            )
        ]
    return value


_HEX_ID = re.compile(r"\b[0-9a-f]{12}\b")


def _strip_volatile(text: str) -> Any:
    try:
        return _canon(json.loads(text))
    except ValueError:
        kept = [line for line in text.splitlines() if "run id" not in line]
        return _HEX_ID.sub("<id>", "\n".join(kept))


@pytest.mark.parametrize("name", sorted(SAMPLE_ARGS))
def test_json_is_one_parseable_document_at_debug(
    name: str, cli: Callable[..., Any], tmp_path: Any
) -> None:
    cmd = next(c for c in all_commands() if c.name == name)
    sample = _prepare(name, cli, tmp_path)
    args = [*sample, "--format", "json"] if cmd.emits_data else sample
    result = cli("-vv", *args, env_extra=ENV)
    assert result.exit_code == 0, result.stderr
    if cmd.emits_data:
        json.loads(result.stdout)  # exactly one document, nothing else on stdout
    assert result.stderr  # DEBUG logging produced records, all on stderr


@pytest.mark.parametrize("name", sorted(SAMPLE_ARGS))
def test_stdout_identical_across_log_levels_and_tracing(
    name: str, cli: Callable[..., Any], tmp_path: Any
) -> None:
    cmd = next(c for c in all_commands() if c.name == name)

    def once(index: int, *flags: str, tracing: bool = False) -> Any:
        def bound(*args: str, env_extra: dict[str, str] | None = None) -> Any:
            extra = dict(env_extra or {})
            if name == "backtest.holdout":
                # Every comparison needs the same untouched exposure state. Repeating
                # on one database correctly contaminates subsequent experiments.
                extra["SOBRES_DB_URL"] = f"sqlite:///{tmp_path / f'holdout-{index}.db'}"
            return cli(*args, env_extra=extra)

        sample = _prepare(name, bound, tmp_path)
        arguments = [*sample, "--format", "json"] if cmd.emits_data else sample
        extra = {**ENV, **({"OTEL_TRACES_EXPORTER": "console"} if tracing else {})}
        return bound(*flags, *arguments, env_extra=extra)

    quiet = once(0)
    loud = once(1, "-vv")
    traced = once(2, tracing=True)
    assert quiet.exit_code == loud.exit_code == traced.exit_code == 0
    assert _strip_volatile(quiet.stdout) == _strip_volatile(loud.stdout)
    assert _strip_volatile(quiet.stdout) == _strip_volatile(traced.stdout)


@pytest.mark.parametrize("name", sorted(SAMPLE_ARGS))
def test_same_inputs_produce_identical_output_twice(
    name: str, cli: Callable[..., Any], tmp_path: Any
) -> None:
    cmd = next(c for c in all_commands() if c.name == name)
    if name in STATEFUL:
        return  # the second run legitimately differs (rows removed, ids created)
    sample = _prepare(name, cli, tmp_path)
    args = [*sample, "--format", "json"] if cmd.emits_data else sample
    first = cli(*args, env_extra=ENV)
    for a in PREPARE.get(name, []):
        cli(*a, env_extra=ENV)
    second = cli(*args, env_extra=ENV)
    assert _strip_volatile(first.stdout) == _strip_volatile(second.stdout)


@pytest.mark.parametrize("name", sorted(SAMPLE_ARGS))
def test_disclaimer_rule_per_command(name: str, cli: Callable[..., Any], tmp_path: Any) -> None:
    from sobres.cli.render import DISCLAIMER

    cmd = next(c for c in all_commands() if c.name == name)
    if not cmd.emits_data:
        return
    table = cli(*_prepare(name, cli, tmp_path), "--format", "table", env_extra=ENV)
    assert (DISCLAIMER in table.stdout) == cmd.report
    for fmt in ("json", "csv"):
        out = cli(*_prepare(name, cli, tmp_path), "--format", fmt, env_extra=ENV)
        assert DISCLAIMER not in out.stdout


@pytest.mark.parametrize("name", ["data.prices", "data.macro", "data.factors", "data.fx"])
def test_data_stdout_bytes_stable_with_fixed_state(
    name: str, cli: Callable[..., Any], monkeypatch: pytest.MonkeyPatch, tmp_path: Any
) -> None:
    """Scenario: Stable data output under instrumentation (0001)."""
    from sobres.data.cache import ObservationCache
    from tests.conftest import FROZEN_NOW

    original_init = ObservationCache.__init__

    def fixed_clock(self: ObservationCache, store: Any, **kwargs: Any) -> None:
        original_init(self, store, clock=lambda: FROZEN_NOW)

    monkeypatch.setattr(ObservationCache, "__init__", fixed_clock)
    # an output folder goes under tmp_path, never the working directory
    args = [a.replace("{tmp}", str(tmp_path)) for a in [*SAMPLE_ARGS[name], "--format", "json"]]
    cli(*args, env_extra=ENV)  # Every measured run starts from the same warm cache.
    quiet = cli(*args, env_extra=ENV)
    loud = cli("-vv", *args, env_extra=ENV)
    traced = cli(*args, env_extra={**ENV, "OTEL_TRACES_EXPORTER": "console"})
    assert quiet.exit_code == loud.exit_code == traced.exit_code == 0
    assert quiet.stdout == loud.stdout == traced.stdout


def test_every_command_with_required_params_declares_an_example() -> None:
    """Scenario: Declaration is enforced (0014)."""
    from sobres.registry import all_commands

    missing = [
        cmd.name
        for cmd in all_commands()
        if any(f.is_required() for f in cmd.params.model_fields.values()) and not cmd.example
    ]
    assert not missing, f"commands with required parameters but no example: {missing}"
    wrong = [
        cmd.name
        for cmd in all_commands()
        if cmd.example
        and not cmd.example.startswith(cmd.cli_name + " ")
        and cmd.example != cmd.cli_name
    ]
    assert not wrong, f"examples must begin with their own CLI name: {wrong}"
