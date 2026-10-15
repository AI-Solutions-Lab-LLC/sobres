"""``sobres backtest`` against the synthetic options world (0030)."""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

from sobres.registry import all_commands

Cli = Callable[..., Any]
ROOT = Path(__file__).resolve().parents[2]
STRATEGY = ROOT / "strategies" / "bracket-call-v1.toml"
RUN = (
    "--start",
    "2025-01-01",
    "--end",
    "2026-09-30",
    "--index",
    "all",
    "--min-trades",
    "2",
    "--resamples",
    "300",
    "--holdout-seasons",
    "1",
    "--data-mode",
    "retrospective",
    "--sample-per-quarter",
    "0",
    "--max-requests",
    "100000",
    "--monitor",
    "off",
)


def _ok(cli: Cli, *args: str) -> dict[str, Any]:
    result = cli(*args, "--format", "json")
    assert result.exit_code == 0, result.stderr
    return json.loads(result.stdout)  # type: ignore[no-any-return]


def _add(cli: Cli) -> None:
    _ok(cli, "backtest", "strategy", "add", str(STRATEGY))


def _run(cli: Cli, tmp_path: Path, *extra: str) -> dict[str, Any]:
    return _ok(cli, "backtest", "run", "bracket-call-v1", *RUN, "--out", str(tmp_path), *extra)


def test_bh31_run_refuses_an_unnamed_strategy(cli: Cli, make_context: Callable[..., Any]) -> None:
    """Scenario: BH31 A run needs a stored name."""
    result = cli("backtest", "run", "my-idea")
    assert result.exit_code == 2 and "backtest strategy add" in result.stderr
    assert make_context().storage.backtests.list_strategies() == []


def test_bh32_changed_file_needs_new_version(cli: Cli, tmp_path: Path) -> None:
    """Scenario: BH32 A changed file is a new version."""
    _add(cli)
    edited = tmp_path / "edited.toml"
    edited.write_text(
        STRATEGY.read_text(encoding="utf-8").replace("as_is = 10", "as_is = 9"), encoding="utf-8"
    )
    refused = cli("backtest", "strategy", "add", str(edited))
    assert refused.exit_code == 2 and "--new-version" in refused.stderr
    added = _ok(cli, "backtest", "strategy", "add", str(edited), "--new-version")
    assert added["rows"][0]["version"] == 2
    v1 = _ok(cli, "backtest", "strategy", "show", "bracket-call-v1", "--version", "1")
    assert {r["param"]: r["as_is"] for r in v1["rows"]}["entry_offset"] == "10"


def test_bh33_fixture_run_persists_run_trials_trades(
    cli: Cli, tmp_path: Path, make_context: Callable[..., Any]
) -> None:
    """Scenario: BH33 A fixture run is stored end to end."""
    _add(cli)
    doc = _run(cli, tmp_path, "--optimizer", "random", "--trials", "5")
    store = make_context().storage.backtests
    run = store.get_run(doc["run_id"])
    # five searched trials plus the as-is strategy at the two cheaper fills
    assert run is not None and run.n_trials == 7 and run.holdout_seasons == ("2026Q3",)
    trials = store.trials(run.id)
    assert len(trials) == 7 and all(len(t.params) == 10 for t in trials)
    assert sum(t.state == "cost_sensitivity" for t in trials) == 2
    assert trials[0].params == store.get_strategy("bracket-call-v1").params  # type: ignore[union-attr]
    trades = store.trades(trials[0].id)
    assert trades and {t.trial_id for t in trades} == {trials[0].id}
    text = Path(doc["report_path"]).read_text(encoding="utf-8")
    assert "p5 / p25 / p50 / p75 / p95" in text and "## 6. Sample size and power" in text


def test_bh34_report_regenerates_byte_identical(cli: Cli, tmp_path: Path) -> None:
    _add(cli)
    doc = _run(cli, tmp_path)
    first = Path(doc["report_path"]).read_text(encoding="utf-8")
    again = _ok(cli, "backtest", "report", doc["run_id"])
    assert "identical" in again["message"]
    assert Path(doc["report_path"]).read_text(encoding="utf-8") == first


def test_bh12_same_inputs_same_report_body(cli: Cli, tmp_path: Path) -> None:
    """Scenario: BH12 Same inputs, same hash."""
    _add(cli)
    a = _run(cli, tmp_path / "a")
    b = _run(cli, tmp_path / "b")
    assert a["run_id"] != b["run_id"]
    assert a["summary"]["analysis_sha256"] == b["summary"]["analysis_sha256"]


def test_bh35_second_opening_refused_and_reopen_stamps(
    cli: Cli, tmp_path: Path, make_context: Callable[..., Any]
) -> None:
    """Scenario: BH35 Held-out seasons open once."""
    _add(cli)
    doc = _run(cli, tmp_path)
    opened = _ok(cli, "backtest", "holdout", doc["run_id"], "--trial", "0")
    assert any(r["split"] == "holdout" for r in opened["rows"])
    again = cli("backtest", "holdout", doc["run_id"], "--trial", "0")
    assert again.exit_code == 2 and "--reopen" in again.stderr
    _ok(cli, "backtest", "holdout", doc["run_id"], "--trial", "0", "--reopen")
    run = make_context().storage.backtests.get_run(doc["run_id"])
    assert run is not None and run.holdout_contaminated
    assert "contaminated" in Path(run.report_path or "").read_text(encoding="utf-8")


def test_bh36_sample_size_from_pilot(cli: Cli, tmp_path: Path) -> None:
    _add(cli)
    doc = _run(cli, tmp_path)
    sized = _ok(cli, "backtest", "sample-size", doc["run_id"], "--delta", "0.05")
    row = sized["rows"][0]
    assert row["edge"] == 0.05 and row["needed"] >= row["needed_iid"] > 0


def test_runs_and_trades_list_what_was_stored(cli: Cli, tmp_path: Path) -> None:
    _add(cli)
    doc = _run(cli, tmp_path)
    runs = _ok(cli, "backtest", "runs")
    assert [r["run"] for r in runs["rows"]] == [doc["run_id"]]
    trades = _ok(cli, "backtest", "trades", doc["run_id"])
    assert trades["rows"] and {"ticker", "leg", "status", "net_pnl"} <= set(trades["rows"][0])


def test_bh37_every_named_command_and_flag_exists() -> None:
    """Scenario: BH37 The skill names only real commands."""
    skill = (ROOT / ".claude" / "skills" / "backtest" / "SKILL.md").read_text(encoding="utf-8")
    names = {c.name: c for c in all_commands()}
    for line in re.findall(r"sobres (backtest [^\n`]+)", skill):
        words = line.split()
        path = []
        for w in words:
            if w.startswith("-") or w.startswith("<") or "/" in w or "." in w:
                break
            path.append(w.replace("-", "_"))
        while path and ".".join(path) not in names:
            path.pop()
        assert path, line
        command = names[".".join(path)]
        fields = {f.replace("_", "-") for f in command.params.model_fields}
        for flag in re.findall(r"--([a-z][a-z0-9-]+)", line):
            assert flag in fields or flag in ("format", "help"), f"{line}: --{flag}"


def test_a_provider_failure_marks_the_event_and_the_run_continues(
    cli: Cli, tmp_path: Path, monkeypatch: Any
) -> None:
    from sobres.cli.commands import backtest as bt
    from sobres.core.errors import ProviderError

    calls = {"n": 0}
    real = bt._bracket_event

    def flaky(*a: Any, **kw: Any) -> Any:
        calls["n"] += 1
        if calls["n"] == 1:
            raise ProviderError("timeout", provider="fake")
        return real(*a, **kw)

    monkeypatch.setattr(bt, "_bracket_event", flaky)
    _add(cli)
    doc = _ok(
        cli, "backtest", "run", "bracket-call-v1", *RUN, "--workers", "1", "--out", str(tmp_path)
    )
    assert "excluded:provider_error" in Path(doc["report_path"]).read_text(encoding="utf-8")


def test_strict_and_budget_checks_precede_loading(cli: Cli, monkeypatch: Any) -> None:
    from sobres.cli.commands import backtest as bt

    _add(cli)

    def forbidden(*args: Any, **kwargs: Any) -> None:
        raise AssertionError("provider loading must not run")

    monkeypatch.setattr(bt, "_load_bracket", forbidden)
    strict = cli("backtest", "run", "bracket-call-v1")
    assert strict.exit_code == 2 and "historical index membership" in strict.stderr
    grid = cli("backtest", "run", "bracket-call-v1", *RUN, "--optimizer", "grid", "--trials", "5")
    assert grid.exit_code == 2 and "cannot truncate" in grid.stderr
    none = cli("backtest", "run", "bracket-call-v1", *RUN, "--trials", "2")
    assert none.exit_code == 2 and "only one trial" in none.stderr


def test_holdout_quotes_are_not_loaded_and_artifacts_repair(
    cli: Cli,
    tmp_path: Path,
    monkeypatch: Any,
    make_context: Callable[..., Any],
) -> None:
    from sobres.cli.commands import backtest as bt
    from sobres.core.options.calendar import release_date

    _add(cli)
    real = bt._bracket_event
    dates = []

    def observed(event: Any, *args: Any, **kwargs: Any) -> Any:
        dates.append(release_date(event))
        return real(event, *args, **kwargs)

    monkeypatch.setattr(bt, "_bracket_event", observed)
    doc = _run(cli, tmp_path)
    assert dates and max(dates).isoformat() < "2026-07-01"
    folder = Path(doc["report_path"]).parent
    original = {p.relative_to(folder): p.read_bytes() for p in folder.rglob("*") if p.is_file()}
    assert {"README.md", "sample.md", "trials.md", "queries.sql", "report-r001.md"} <= {
        str(p) for p in original
    }
    for p in original:
        (folder / p).unlink()
    monkeypatch.setattr(
        bt, "_bracket_event", lambda *a, **k: (_ for _ in ()).throw(AssertionError("network"))
    )
    _ok(cli, "backtest", "report", doc["run_id"])
    assert all((folder / p).read_bytes() == content for p, content in original.items())
    record = make_context().storage.backtests.get_run(doc["run_id"])
    assert record.summary["input_snapshot"] and not record.summary["artifact_pending"]


def test_feasibility_stop_is_unranked_and_persisted(cli: Cli, tmp_path: Path) -> None:
    _add(cli)
    doc = _run(cli, tmp_path, "--min-trades", "100000", "--monitor", "futility")
    assert doc["summary"]["checkpoints"][0]["decision"] == "feasibility_futility"
    assert all(row["objective"] is None for row in doc["rows"])
    assert "feasibility_futility" in Path(doc["report_path"]).read_text(encoding="utf-8")


def test_reservation_crosses_names_and_serializes_claims(
    cli: Cli,
    tmp_path: Path,
    make_context: Callable[..., Any],
) -> None:
    from dataclasses import replace

    from sobres.core.errors import StorageConflictError

    _add(cli)
    doc = _run(cli, tmp_path)
    store = make_context().storage.backtests
    original = store.get_run(doc["run_id"])
    clone = replace(original, id="renamed-study", selection_seasons=original.holdout_seasons)
    store.save_run(clone, [], [])
    reserved = store.reserve_holdout(original.id, "frozen-candidate")
    assert reserved.holdout_contaminated
    assert reserved.summary["holdout_reservation"]["overlapping_runs"] == [clone.id]
    import pytest

    with pytest.raises(StorageConflictError):
        store.reserve_holdout(original.id, "other-candidate")


def test_replay_uses_retained_inputs_without_providers(
    cli: Cli, tmp_path: Path, monkeypatch: Any
) -> None:
    from sobres.cli.commands import backtest as bt

    _add(cli)
    first = _run(cli, tmp_path)

    def forbidden(*args: Any, **kwargs: Any) -> None:
        raise AssertionError("replay must never consult providers")

    monkeypatch.setattr(bt, "_load_bracket", forbidden)
    again = _ok(
        cli,
        "backtest",
        "run",
        "bracket-call-v1",
        "--replay-run",
        first["run_id"],
        "--data-mode",
        "retrospective",
        "--resamples",
        "300",
        "--min-trades",
        "2",
        "--out",
        str(tmp_path),
    )
    assert again["rows"][0]["mean"] == first["rows"][0]["mean"]
    assert again["rows"][0]["n"] == first["rows"][0]["n"]
    assert again["summary"]["replay_source"] == first["run_id"]
    held = cli("backtest", "holdout", again["run_id"], "--trial", "0")
    assert held.exit_code == 2 and "selection-only" in held.stderr


MAX_ITM = ROOT / "strategies" / "max-itm-call-v1.toml"


def test_mx13_universe_file_required_and_stated(cli: Cli, tmp_path: Path) -> None:
    """Scenario: MX13 Universe file required and stated (0031).

    The synthetic world has no intraday quotes, so the run is also MX14's daily-close case.
    BRVO reports before the open, so its prior events have quotes through ``S-1`` in the
    synthetic world (an after-close name's ``S-1`` is its release day, which the world lacks).
    """
    import hashlib

    _ok(cli, "backtest", "strategy", "add", str(MAX_ITM))
    missing = cli("backtest", "run", "max-itm-call-v1", *RUN, "--out", str(tmp_path))
    assert missing.exit_code == 2 and "options liquid-universe" in missing.stderr
    universe = tmp_path / "2026-10-14.json"
    universe.write_text(
        json.dumps({"date": "2026-10-14", "tickers": ["BRVO"], "failures": {}}), encoding="utf-8"
    )
    doc = _ok(
        cli, "backtest", "run", "max-itm-call-v1", *RUN, "--out", str(tmp_path),
        "--universe-file", str(universe),
    )  # fmt: skip
    trades = _ok(cli, "backtest", "trades", doc["run_id"])["rows"]
    assert trades and {r["ticker"] for r in trades} == {"BRVO"}
    # every BRVO event is either replayed or excluded for a named reason; in the synthetic world
    # the later ones project no profit at the report close (D13), the earlier lack history
    assert {r["reason"] for r in trades if r["status"] == "excluded"} <= {
        "insufficient_history", "no_projected_profit", "not_opened",
    }  # fmt: skip
    traded = [r for r in trades if r["status"] == "resolved"]
    assert all(r["leg"] == "ITM:daily_close" for r in traded)
    for r in traded:  # at least $1,000 of premium with the fewest contracts (MX18)
        n = round(r["fees"] / 1.30)
        assert 100 * n * r["entry_price"] >= 1000 > 100 * (n - 1) * r["entry_price"]
    report = Path(doc["report_path"]).read_text(encoding="utf-8")
    first = report.split("## 2.")[0]
    assert "chosen by today's spreads (2026-10-14 universe file)" in first
    assert "price_basis: daily_close" in first
    assert "Sized trades" in report and "Premium-weighted return" in report
    # the manifest records the file's path, date and hash; the report's run table shows it
    digest = hashlib.sha256(universe.read_bytes()).hexdigest()
    assert digest in first and "2026-10-14" in first
    assert "cap_max None" in first and "cap_min None" in first  # no cap band (MX2)
