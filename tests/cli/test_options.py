"""``sobres options``: the command family over the synthetic options world (0018 C2a).

Every command runs offline against ``tests/fixtures/options/world.json`` (seeded random
walks and Black-Scholes prices: synthetic, and it says so). Expected values are either
read off the world's layout (4 tickers, 7 quarters, one revised quarter each) or are
arithmetic identities over the printed columns, never numbers the code produced.

Scenarios: EO10 No calibration table means no actionable candidate; EO23 Default
parameters are printed with every result; OB12 Regime window versus pre-regime training;
OB13 Pre-regime training is opt-in; EO7 Cap validation and cash accounting.
"""

from __future__ import annotations

import json
import statistics
from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from sobres.registry import all_commands, get_command

Cli = Callable[..., Any]
END = "2026-09-01"


# The synthetic world has three Information Technology names and one Health Care name. These
# tests were written for the technology-only universe of 0018; since 0030 every sector is
# admitted by default, so they pin the old universe with --sectors to keep proving the same
# behavior. The all-sector default has its own tests (BH1, BH2).
TECH_ONLY = ("--sectors", "Information Technology")
SECTOR_COMMANDS = {"universe", "scan", "backtest", "sweep", "score", "publish"}


def _json(cli: Cli, *args: str, env: dict[str, str] | None = None) -> dict[str, Any]:
    pinned = (
        TECH_ONLY
        if len(args) > 1
        and args[0] == "options"
        and args[1] in SECTOR_COMMANDS
        and "--sectors" not in args
        else ()
    )
    result = cli(*args, *pinned, "--format", "json", env_extra=env)
    assert result.exit_code == 0, result.stderr
    return json.loads(result.stdout)  # type: ignore[no-any-return]


def _rows(doc: dict[str, Any]) -> list[dict[str, Any]]:
    return doc["rows"]  # type: ignore[no-any-return]


# --- the family in the registry ----------------------------------------------------


def test_the_family_is_declared_with_examples_and_long_running_where_needed() -> None:
    names = {c.name for c in all_commands() if c.name.startswith("options.")}
    assert names == {
        "options.universe",
        "options.calendar",
        "options.iv",
        "options.ramp",
        "options.hedge_sector",
        "options.scan",
        "options.scan_report",
        "options.backtest",
        "options.sweep",
        "options.score",
        "options.models",
        "options.promote",
        "options.evaluate",
        "options.publish",
        "options.recommendations",
        "options.threshold.set",
        "options.position.record",
        "options.position.list",
        "options.position.close",
        "options.position.tracker",
        "options.check",
        "options.liquid_universe",
    }
    for name in names:
        assert get_command(name).example, name
    long = {n for n in names if get_command(n).long_running}
    assert long == {
        "options.backtest",
        "options.sweep",
        "options.score",
        "options.scan_report",
        "options.position.tracker",
        "options.check",
        "options.liquid_universe",
    }


def test_a_usage_error_shows_the_command_example(cli: Cli) -> None:
    result = cli("options", "backtest", "--entry", "T-3", env_extra=None)
    assert result.exit_code == 2
    assert "outside the allowed window T-15..T-5" in result.stderr
    assert "sobres options backtest" in result.stderr  # the example in the hint


# --- universe ---------------------------------------------------------------------


def test_universe_counts_admitted_and_excluded_names(cli: Cli) -> None:
    doc = _json(cli, "options", "universe", "--as-of", "2026-05-01")
    by = {r["ticker"]: r for r in _rows(doc)}
    assert {t for t, r in by.items() if r["status"] == "included"} == {"ALFA", "BRVO", "CHLI"}
    assert by["DLTA"]["status"] == "excluded" and by["DLTA"]["reason"] == "sector_excluded"
    assert doc["coverage"] == {"included": 3, "sector_excluded": 1}
    assert doc["band_counts"] == {"200B": 3, "500B": 3, "no_ceiling": 3}


def test_universe_admits_named_sectors_and_lists_unknown_names(cli: Cli) -> None:
    doc = _json(
        cli, "options", "universe", "--as-of", "2026-05-01",
        "--sectors", "information technology,health care", "--tickers", "ALFA", "DLTA", "ZZZZ",
    )  # fmt: skip
    by = {r["ticker"]: r for r in _rows(doc)}
    assert by["DLTA"]["status"] == "included" and by["DLTA"]["sector"] == "Health Care"
    assert by["ZZZZ"]["status"] == "unavailable" and by["ZZZZ"]["reason"] == "no_cap_or_sector"
    assert doc["parameters"]["sectors"] == "Information Technology,Health Care"


def test_bh1_default_universe_admits_every_sector(cli: Cli) -> None:
    """Scenario: BH1 Every sector by default."""
    result = cli("options", "universe", "--as-of", "2026-05-01", "--format", "json")
    assert result.exit_code == 0, result.stderr
    doc = json.loads(result.stdout)
    by = {r["ticker"]: r for r in _rows(doc)}
    assert by["DLTA"]["status"] == "included" and by["DLTA"]["sector"] == "Health Care"
    assert "sector_excluded" not in doc["coverage"]
    assert doc["parameters"]["sectors"] == "all"
    only = _json(cli, "options", "universe", "--as-of", "2026-05-01", "--sectors", "Health Care")
    assert {r["ticker"] for r in _rows(only) if r["status"] == "included"} == {"DLTA"}


def test_bh2_deprecated_sector_flags_warn_and_change_nothing(cli: Cli) -> None:
    """Scenario: BH2 Deprecated sector flags."""
    plain = cli("options", "universe", "--as-of", "2026-05-01", "--format", "json")
    flagged = cli(
        "options", "universe", "--as-of", "2026-05-01", "--diversifier-sector", "energy",
        "--format", "json",
    )  # fmt: skip
    assert plain.exit_code == flagged.exit_code == 0, flagged.stderr
    assert _rows(json.loads(plain.stdout)) == _rows(json.loads(flagged.stdout))
    assert "deprecated" in flagged.stderr


def test_universe_cap_band_is_a_parameter(cli: Cli) -> None:
    doc = _json(cli, "options", "universe", "--as-of", "2026-05-01", "--cap-max", "100e9")
    by = {r["ticker"]: r["reason"] for r in _rows(doc)}
    assert by["CHLI"] == "cap_above_band"  # a 120B name over a 100B ceiling
    doc = _json(cli, "options", "universe", "--as-of", "2026-05-01", "--no-cap-ceiling")
    assert doc["coverage"]["included"] == 3


# --- calendar ---------------------------------------------------------------------


def test_calendar_lists_every_version_and_flags_a_moved_release(cli: Cli) -> None:
    doc = _json(cli, "options", "calendar", "--from", "2025-11-01", "--to", "2025-11-30")
    rows = _rows(doc)
    assert len(rows) == 8  # four names, an estimate and a confirmation each
    assert doc["revised_events"] == 4
    for name in ("ALFA", "BRVO", "CHLI", "DLTA"):
        v1, v2 = [r for r in rows if r["ticker"] == name]
        assert (v1["version"], v1["status"], v1["revised"]) == (1, "estimated", False)
        assert (v2["version"], v2["status"], v2["revised"]) == (2, "confirmed", True)
        assert v1["release"] != v2["release"]
        assert v1["available_at"] < v2["available_at"]


def test_calendar_stores_an_immutable_artifact_beside_the_database(
    cli: Cli, tmp_path: Path
) -> None:
    args = ("options", "calendar", "--from", "2026-05-01", "--to", "2026-08-31")
    first = _json(cli, *args)
    second = _json(cli, *args)
    assert first["artifact_id"] == second["artifact_id"]  # same content, same artifact
    root = tmp_path / "data" / "artifacts" / "options"
    assert (root / f"events-{first['artifact_id']}.parquet").is_file()
    assert (root / f"events-{first['artifact_id']}.json").is_file()
    subset = _json(cli, *args, "--tickers", "ALFA")
    assert subset["artifact_id"] != first["artifact_id"]


def test_calendar_rejects_a_reversed_window(cli: Cli) -> None:
    result = cli("options", "calendar", "--from", "2026-08-31", "--to", "2026-05-01")
    assert result.exit_code == 2 and "--to must not be before --from" in result.stderr


# --- iv, ramp, hedge-sector ----------------------------------------------------------


def test_iv_lists_every_session_and_never_zero_fills_an_unavailable_one(cli: Cli) -> None:
    doc = _json(cli, "options", "iv", "ALFA", "--lookback", "30", "--as-of", "2026-08-04")
    rows = _rows(doc)
    assert len(rows) == 30
    missing = [r for r in rows if r["iv30"] is None]
    assert missing and all(r["reason"] for r in missing)
    assert {r["reason"] for r in missing} <= {"missing_bracket", "no_close"}
    assert all(r["iv30"] > 0 for r in rows if r["iv30"] is not None)
    assert doc["rank"] is None and doc["rank_reason"] == "insufficient_history"
    assert doc["percentile"] is None


def test_ob4_iv_reads_contracts_bounded_by_expiry_and_strike(
    make_context: Callable[..., Any],
) -> None:
    """OB4 IV reads contracts near the money only: each monthly contract read carries an
    expiry window and a strike band."""
    from sobres.cli.commands.options import OptionsIvParams, iv

    ctx = make_context()
    world = ctx._options_world()
    calls: list[dict[str, Any]] = []
    whole = world.contracts

    def recording(underlying_id: str, as_of: date, **bounds: Any) -> Any:
        calls.append({"as_of": as_of, **bounds})
        return whole(underlying_id, as_of, **bounds)

    world.contracts = recording
    table = iv(OptionsIvParams(ticker="ALFA", lookback=30, as_of=date(2026, 8, 4)), ctx)
    assert calls and any(r["iv30"] is not None for r in table.rows)
    for call in calls:
        assert call["expiry_from"] == call["as_of"] < call["expiry_to"]
        assert 0 < call["strike_min"] < call["strike_max"]


def test_ramp_is_the_iv_change_in_points_per_prior_event(cli: Cli) -> None:
    doc = _json(cli, "options", "ramp", "ALFA", "--as-of", END)
    rows = _rows(doc)
    assert len(rows) == 7  # one per quarter
    for r in rows:
        assert r["ramp_points"] == pytest.approx(100 * (r["iv_exit"] - r["iv_entry"]), abs=2e-4)
    last3 = [r["ramp_points"] for r in rows[-3:]]
    assert doc["status"] == "ok"
    assert doc["positive_count"] == sum(1 for x in last3 if x > 0)
    assert doc["median_ramp"] == pytest.approx(statistics.median(last3), abs=2e-4)


def test_ramp_with_too_few_prior_events_says_insufficient_history(cli: Cli) -> None:
    doc = _json(cli, "options", "ramp", "ALFA", "--as-of", "2025-07-01")
    assert doc["status"] == "insufficient_history"
    assert doc["positive_count"] is None and doc["median_ramp"] is None


def test_hedge_sector_labels_a_hedge_only_when_beta_is_negative(cli: Cli) -> None:
    doc = _json(cli, "options", "hedge-sector", "--as-of", "2024-12-31")
    rows = _rows(doc)
    assert [r["beta"] for r in rows] == sorted(r["beta"] for r in rows)  # lowest first
    assert [r["rank"] for r in rows] == list(range(1, len(rows) + 1))
    for r in rows:
        assert (r["label"] == "hedge") == (r["beta"] < 0)
        assert r["observations"] == 252
    negatives = [r["sector"] for r in rows if r["beta"] < 0]
    assert doc["any_negative"] == bool(negatives)
    if negatives:
        assert all(name in doc["statement"] for name in negatives)
    assert doc["suggested"] == rows[0]["sector"]
    assert any("no price history for" in n for n in doc["notes"])  # sectors with no ETF data


def test_hedge_sector_records_nothing(cli: Cli, make_context: Callable[..., Any]) -> None:
    _json(cli, "options", "hedge-sector", "--as-of", "2024-12-31")
    ctx = make_context()
    assert ctx.storage.models.list("strategy") == [] and ctx.storage.models.list("score") == []


# --- scan --------------------------------------------------------------------------


def test_eo10_no_calibration_table_means_no_actionable_candidate(cli: Cli) -> None:
    """Scenario: EO10 No calibration table means no actionable candidate."""
    doc = _json(cli, "options", "scan", "--as-of", "2026-07-24", "--threshold", "0.10")
    rows = _rows(doc)
    candidates = [r for r in rows if r["score"] is not None]
    assert candidates
    above = [r for r in candidates if r["score"] >= 0.10]
    assert above and all(r["status"] == "above_threshold, uncalibrated" for r in above)
    assert not any(r["status"] == "actionable" for r in rows)
    assert all(r["label"].startswith("research") for r in rows)
    assert doc["calibrated"] is False and doc["parameters"]["threshold_state"] == "uncalibrated"
    assert any("no held-out calibration table" in n for n in doc["notes"])


def test_scan_below_the_threshold_is_only_a_candidate(cli: Cli) -> None:
    doc = _json(cli, "options", "scan", "--as-of", "2026-07-24", "--threshold", "0.99")
    assert {r["status"] for r in _rows(doc) if r["score"] is not None} == {"candidate"}


def test_scan_rows_carry_the_evidence_a_reader_needs(cli: Cli) -> None:
    doc = _json(cli, "options", "scan", "--as-of", "2026-07-24")
    for r in (r for r in _rows(doc) if r["score"] is not None):
        assert r["contract"] and r["call_mid"] > 0 and r["spread"] >= 0
        assert r["exit_by"] and r["entry"].startswith("T-")
        assert r["max_debit"] == pytest.approx(r["call_mid"] * 100, rel=0.05)  # ask + fee vs mid
        parts = [r[f"c_{n}"] for n in ("ramp_count", "median_ramp", "spread", "liquidity",
                                       "iv_rank", "trend", "macro")]  # fmt: skip
        assert all(0.0 <= x <= 1.0 for x in parts)
        assert r["score"] == pytest.approx(sum(parts) / 7, abs=1e-3)  # equal weights, 4 dp rounding


def test_scan_entry_filter_keeps_only_that_offset(cli: Cli) -> None:
    every = _rows(_json(cli, "options", "scan", "--as-of", "2026-07-24"))
    offsets = {r["entry"] for r in every}
    assert offsets
    one = sorted(offsets)[0]
    kept = _rows(_json(cli, "options", "scan", "--as-of", "2026-07-24", "--entry", one))
    assert kept and {r["entry"] for r in kept} == {one}


def test_eo23_default_parameters_are_printed_with_every_result(cli: Cli) -> None:
    """Scenario: EO23 Default parameters are printed with every result."""
    doc = _json(cli, "options", "backtest", "--end", END)
    p = doc["parameters"]
    assert p["sleeve_usd"] == 5000.0 and p["sleeve_fraction"] == 0.05
    assert p["account_equity"] == 100000.0 and p["per_name_cap"] == 0.05
    assert p["training"] == "current-regime" and p["regime_start"] == "2025-01-20"
    assert p["diversifier_sector"] == "none"
    assert p["threshold"] == 0.60 and p["threshold_state"] == "uncalibrated"
    table = cli("options", "backtest", "--end", END, "--format", "table")
    line = next(x for x in table.stdout.splitlines() if x.startswith("parameters:"))
    assert "sleeve $5,000 (0.05 of $100,000)" in line
    assert "per-name cap 5%" in line and "training current-regime from 2025-01-20" in line
    assert "sectors all" in line and "threshold 0.60 (uncalibrated)" in line


# --- backtest ----------------------------------------------------------------------


def test_backtest_keeps_every_event_and_each_failure_reason(cli: Cli) -> None:
    doc = _json(cli, "options", "backtest", "--end", END)
    rows = _rows(doc)
    assert len(rows) == 21  # 3 admitted names x 7 quarters
    early = [r for r in rows if r["status"] == "none"]
    assert len(early) == 9 and all(r["reason"] == "insufficient_history" for r in early)
    resolved = [r for r in rows if r["status"] == "resolved"]
    assert len(resolved) == 12
    assert doc["summary"]["events"] == 12 and doc["summary"]["resolved"] == 12


def test_backtest_ledger_rows_are_ask_in_bid_out_less_commissions(cli: Cli) -> None:
    rows = [r for r in _rows(_json(cli, "options", "backtest", "--end", END))
            if r["status"] == "resolved"]  # fmt: skip
    for r in rows:
        gross = 100 * (r["exit_bid"] - r["entry_ask"])
        net = gross - 2 * 0.65
        debit = 100 * r["entry_ask"] + 0.65
        assert r["net"] == pytest.approx(net, abs=1e-4)  # 1e-4: prices are printed to 6 dp
        assert r["return_on_debit"] == pytest.approx(net / debit, abs=1e-5)  # 1e-5: 6 dp rounding
        assert r["exit_rule"] == "scheduled"


def test_backtest_comparisons_and_evidence_label_are_reported(cli: Cli) -> None:
    doc = _json(cli, "options", "backtest", "--end", END)
    assert set(doc["comparisons"]) == {"cash", "conservative", "midpoint", "stress", "T-1", "T-2"}
    assert doc["comparisons"]["cash"] == 0.0
    assert doc["comparisons"]["midpoint"] >= doc["comparisons"]["conservative"]
    assert doc["comparisons"]["stress"] <= doc["comparisons"]["conservative"]
    assert doc["label"] == "research/inconclusive"
    assert any("only 12 resolved events against a minimum of 100" in c for c in doc["conditions"])
    assert doc["report_hash"]


def test_eo7_a_sleeve_too_small_for_any_contract_spends_nothing_and_never_resets(
    cli: Cli,
) -> None:
    """Scenario: EO7 Cap validation and cash accounting. Cash side."""
    doc = _json(cli, "options", "backtest", "--end", END, "--sleeve-usd", "300")
    sized = [r for r in _rows(doc) if r["contracts"] > 0]
    assert sized == []  # 5% of $300 is $15, under any contract's cost
    port = doc["portfolio"]
    assert port["ending_equity"] == 300.0 and port["final_cash"] == 300.0
    assert port["unaffordable"] == 12 and port["max_drawdown"] == 0.0
    big = _json(cli, "options", "backtest", "--end", END)["portfolio"]
    assert big["max_concurrent"] >= 1 and big["ending_equity"] != big["sleeve"]


def test_backtest_is_deterministic(cli: Cli) -> None:
    a = _json(cli, "options", "backtest", "--end", END)
    b = _json(cli, "options", "backtest", "--end", END)
    assert a == b


def test_backtest_entry_and_exit_rules_change_the_trades(cli: Cli) -> None:
    base = _rows(_json(cli, "options", "backtest", "--end", END))
    other = _rows(
        _json(cli, "options", "backtest", "--end", END, "--entry", "T-7", "--exit", "T-2")
    )
    entries = {r["entry"] for r in base if r["status"] == "resolved"}
    moved = {r["entry"] for r in other if r["status"] == "resolved"}
    assert entries and moved and entries.isdisjoint(moved)


def test_a_target_exits_early_and_is_named_in_the_row(cli: Cli) -> None:
    rows = _rows(_json(cli, "options", "backtest", "--end", END, "--target", "+10%"))
    rules = {r["exit_rule"] for r in rows if r["status"] == "resolved"}
    assert "target" in rules


def test_kelly_sizing_only_reduces_and_states_unavailable_edges(cli: Cli) -> None:
    fixed = _rows(_json(cli, "options", "backtest", "--end", END))
    kelly = _rows(_json(cli, "options", "backtest", "--end", END, "--sizing", "kelly"))
    by_event = {r["event"]: r for r in fixed}
    for r in kelly:
        assert r["contracts"] <= by_event[r["event"]]["contracts"]  # never above fixed-cap
    assert {r["sizing"] for r in kelly if r["status"] == "resolved"} <= {
        "sized", "kelly_unavailable", "cap_exceeded", "insufficient_cash", "kelly_budget_too_small",
    }  # fmt: skip


# --- regime window (OB12, OB13) ------------------------------------------------------


def test_ob13_pre_regime_is_opt_in_and_help_says_why(cli: Cli) -> None:
    """Scenario: OB13 Pre-regime training is opt-in."""
    for command in ("backtest", "sweep", "score"):
        help_text = " ".join(cli("options", command, "--help").stdout.split())
        assert "--training" in help_text
        assert "pre-regime data may describe a different volatility environment" in help_text
        assert "March 2022" in help_text
    doc = _json(cli, "options", "score", "--end", END)
    assert doc["parameters"]["training"] == "current-regime"


def test_ob13_pre_regime_without_history_reports_the_missing_capability(cli: Cli) -> None:
    """Scenario: OB13 Pre-regime training is opt-in. A provider with no history says so."""
    result = cli("options", "backtest", "--training", "pre-regime", "--end", END)
    assert result.exit_code == 5  # insufficient data
    assert "pre-regime training needs events before 2025-01-20" in result.stderr
    assert "March 2022" in result.stderr


def test_ob12_current_regime_uses_no_observation_before_the_regime_start(cli: Cli) -> None:
    """Scenario: OB12 Regime window versus pre-regime training. current-regime half."""
    doc = _json(cli, "options", "backtest", "--end", END, "--regime-start", "2026-02-01")
    rows = _rows(doc)
    assert rows and all(r["release"] >= "2026-02-01" for r in rows)
    # earlier quarters exist in the world, but none may serve as ramp history
    assert all(r["status"] == "none" and r["reason"] == "insufficient_history" for r in rows)


def test_ob12_pre_regime_fits_before_the_start_and_shows_regime_only_beside_combined(
    cli: Cli,
) -> None:
    """Scenario: OB12 Regime window versus pre-regime training. pre-regime half."""
    doc = _json(
        cli, "options", "backtest", "--end", END, "--training", "pre-regime",
        "--regime-start", "2026-02-01",
    )  # fmt: skip
    assert doc["parameters"]["training"] == "pre-regime"
    assert doc["parameters"]["regime_start"] == "2026-02-01"
    line = next(n for n in doc["notes"] if n.startswith("regime-only:"))
    regime_n = int(line.split("regime-only: n ")[1].split(",")[0])
    combined_n = int(line.split("combined: n ")[1].split(",")[0])
    assert 0 < regime_n < combined_n
    assert any(r["release"] < "2026-02-01" for r in _rows(doc))  # earlier quarters are used


# --- sweep and score persist their versions ---------------------------------------------


def test_sweep_reports_every_cell_and_saves_the_best_as_a_strategy_version(
    cli: Cli, make_context: Callable[..., Any]
) -> None:
    doc = _json(cli, "options", "sweep", "--end", END, "--resamples", "100")
    rows = _rows(doc)
    assert len(rows) == doc["n_cells"] == 192  # 4 x 2 x 3 x 2 x 1 x 4
    assert len({r["cell"] for r in rows}) == 192
    assert doc["best_cell"] in {r["cell"] for r in rows}
    assert 0 < doc["p_value"] <= 1
    assert doc["label"] == "research/inconclusive"
    assert doc["strategy_version"] == 1
    ctx = make_context()
    saved = ctx.storage.models.list("strategy")
    assert [(r.name, r.version, r.state) for r in saved] == [
        ("pre-earnings-long-call", 1, "evaluated")
    ]
    assert saved[0].spec["cell"] == doc["best_cell"] and saved[0].spec["grid"] == "default"
    assert saved[0].evidence["n_cells"] == 192


def test_sweep_rerun_reuses_the_identical_version(
    cli: Cli, make_context: Callable[..., Any]
) -> None:
    for _ in range(2):
        doc = _json(cli, "options", "sweep", "--end", END, "--resamples", "100")
    assert doc["strategy_version"] == 1
    assert len(make_context().storage.models.list("strategy")) == 1


def test_exploration_sweep_is_labelled_and_never_saved_as_a_version(
    cli: Cli, make_context: Callable[..., Any]
) -> None:
    doc = _json(cli, "options", "sweep", "--exploration", "--end", END, "--resamples", "20")
    assert doc["label"] == "exploration" and doc["n_cells"] > 192
    assert doc["strategy_version"] is None
    assert any("refused as evidence for a threshold or a promotion" in n for n in doc["notes"])
    assert make_context().storage.models.list("strategy") == []


def test_score_saves_a_version_but_a_single_season_is_not_a_calibrated_threshold(
    cli: Cli, make_context: Callable[..., Any]
) -> None:
    doc = _json(cli, "options", "score", "--end", END)
    comps = [r for r in _rows(doc) if r["section"] == "component"]
    assert [r["name"] for r in comps] == [
        "ramp_count", "median_ramp", "spread", "liquidity", "iv_rank", "trend", "macro",
    ]  # fmt: skip
    assert sum(r["weight"] for r in comps) == pytest.approx(1.0, abs=1e-5)  # 1e-5: 7 x 6 dp
    unavailable = {r["name"]: r["unavailable_events"] for r in comps}
    assert unavailable["liquidity"] == unavailable["iv_rank"] == unavailable["macro"] == 12
    table = [r for r in _rows(doc) if r["section"] == "calibration"]
    assert table and all(0 <= r["hit_rate"] <= 1 for r in table)
    saved = make_context().storage.models.get("score", "earnings-score", 1)
    assert saved is not None and saved.spec["weights"] == pytest.approx(
        {r["name"]: r["weight"] for r in comps}, abs=1e-5
    )
    assert saved.evidence["calibrated"] is False
    assert any("held-out block is a single season" in c for c in saved.evidence["conditions"])
    # the threshold therefore stays uncalibrated for the next scan
    scan = _json(cli, "options", "scan", "--as-of", "2026-07-24")
    assert scan["calibrated"] is False


def test_a_calibrated_score_makes_rows_at_or_above_the_threshold_actionable(
    cli: Cli, make_context: Callable[..., Any]
) -> None:
    from sobres.data.storage.base import ModelVersionRecord

    ctx = make_context()
    ctx.storage.models.save(
        ModelVersionRecord("score", "earnings-score", 1, {"version": 1, "weights": {}})
    )
    ctx.storage.models.set_state(
        "score", "earnings-score", 1, "evaluated", {"calibrated": True, "calibration": [{"n": 1}]}
    )
    ctx.storage.thresholds.set(
        1, 0.10, actor="test", reason="hand-written evidence", event_id="evt-1"
    )
    doc = _json(cli, "options", "scan", "--as-of", "2026-07-24")
    assert doc["calibrated"] is True and doc["threshold"] == 0.10  # the stored one, not 0.60
    assert doc["parameters"]["threshold_state"] == "calibrated"
    scored = [r for r in _rows(doc) if r["score"] is not None]
    assert scored and all(r["status"] == "actionable" for r in scored if r["score"] >= 0.10)
    explicit = _json(cli, "options", "scan", "--as-of", "2026-07-24", "--threshold", "0.99")
    assert explicit["threshold"] == 0.99  # an explicit flag wins over the stored value


# --- budgets, keys and windows -----------------------------------------------------------


def test_a_request_budget_stops_collection_and_the_result_says_so(cli: Cli) -> None:
    doc = _json(
        cli, "options", "backtest", "--end", END, env={"SOBRES_OPTIONS_REQUEST_BUDGET": "60"}
    )
    assert any("data incomplete" in n and "request budget of 60 exhausted" in n
               for n in doc["notes"])  # fmt: skip
    assert any("provider requests spent: 60" in n for n in doc["provenance"]["notes"])


def test_without_a_fixture_world_or_key_the_error_names_the_setting(cli: Cli) -> None:
    result = cli("options", "universe", env_extra={"SOBRES_FIXTURE_DIR": ""})
    assert result.exit_code == 3
    assert "SOBRES_MASSIVE_API_KEY" in result.stderr
    assert "sobres config set massive_api_key" in result.stderr


def test_a_window_with_no_events_is_insufficient_data(cli: Cli) -> None:
    result = cli("options", "backtest", "--start", "2030-01-01", "--end", "2030-02-01")
    assert result.exit_code == 5 and "no earnings events between" in result.stderr


def test_a_regime_start_after_the_end_is_a_usage_error_before_any_fetch(cli: Cli) -> None:
    result = cli(
        "options", "backtest", "--end", "2025-01-01", "--regime-start", "2025-06-01",
        env_extra={"SOBRES_FIXTURE_DIR": ""},
    )  # fmt: skip
    assert result.exit_code == 2 and "is after the run's end date" in result.stderr


def test_save_run_records_the_parameters_that_produced_the_result(
    cli: Cli, make_context: Callable[..., Any]
) -> None:
    result = cli("options", "backtest", "--end", END, "--save-run", "--format", "json")
    assert result.exit_code == 0 and "saved run" in result.stderr
    runs = make_context().storage.runs.list(command="options.backtest")
    assert len(runs) == 1
    assert runs[0].params["sleeve"] == 0.05 and runs[0].params["training"] == "current-regime"
    assert runs[0].result["parameters"]["sleeve_usd"] == 5000.0


# --- the context wiring without the synthetic world ----------------------------------------


def test_context_uses_test_doubles_before_anything_else(
    make_context: Callable[..., Any],
) -> None:
    ctx = make_context()
    for key in ("options", "earnings", "universe"):
        ctx.sources[key] = object()
    assert ctx.options_source() is ctx.sources["options"]
    assert ctx.earnings_source() is ctx.sources["earnings"]
    assert ctx.universe_source() is ctx.sources["universe"]


def test_context_real_mode_builds_the_massive_adapters_from_the_configured_key(
    make_context: Callable[..., Any],
) -> None:
    ctx = make_context(environ={"SOBRES_MASSIVE_API_KEY": "TEST-KEY-not-real"})
    ctx.sources["options_world"] = None  # as if no fixture world were configured
    assert ctx.options_source().name == "massive"
    assert ctx.earnings_source().name == "massive-benzinga"
    source = ctx.universe_source()
    assert source.name == "yfinance-fundamentals"
    found, missing = source.members(["AAPL", "GLD"], date(2024, 12, 31))
    assert [(m.security_id, m.sector, m.cap_as_of, m.sector_as_of) for m in found] == [
        ("AAPL", "Information Technology", "today", "today")
    ]
    assert missing == ["GLD"]  # an ETF has no fundamentals: named, not guessed


def test_context_real_mode_without_a_key_names_the_setting(
    make_context: Callable[..., Any],
) -> None:
    from sobres.core.errors import ConfigurationError

    ctx = make_context()
    ctx.sources["options_world"] = None
    with pytest.raises(ConfigurationError, match="SOBRES_MASSIVE_API_KEY"):
        ctx.options_source()
    with pytest.raises(ConfigurationError, match="massive_api_key"):
        ctx.earnings_source()


def test_underlying_closes_come_from_the_price_provider_without_a_world(
    make_context: Callable[..., Any],
) -> None:
    ctx = make_context()
    ctx.sources["options_world"] = None
    closes = ctx.underlying_closes("AAPL", date(2024, 12, 2), date(2024, 12, 6))
    assert [d.isoformat() for d, _ in closes] == [
        "2024-12-02", "2024-12-03", "2024-12-04", "2024-12-05", "2024-12-06",
    ]  # fmt: skip
    assert all(c > 0 for _, c in closes)


def test_request_budget_and_artifact_root_follow_the_configuration(
    make_context: Callable[..., Any], tmp_path: Path
) -> None:
    unbounded = make_context()
    assert unbounded.request_budget().limit is None
    capped = make_context(environ={"SOBRES_OPTIONS_REQUEST_BUDGET": "25"})
    assert capped.request_budget().limit == 25
    assert unbounded.options_artifacts_dir() == tmp_path / "data" / "artifacts" / "options"


# --- owner actions, recommendations and paper positions (0018 C2b) -----------------------------


def _seed_recommendation(ctx: Any, score: float, *, expires: str | None = None) -> None:
    from datetime import UTC, datetime

    from sobres.data.storage.base import RecommendationRevisionRecord

    ctx.storage.recommendations.publish(
        RecommendationRevisionRecord(
            "ALFA", "2026Q2", 1, "published",
            {"ticker": "ALFA", "score": score, "contract": "ALFA260918C00105000",
             "exit_by": "2026-09-15"},
            "art-1", "sum-1", "first publication",
            expires_at=datetime.fromisoformat(expires).replace(tzinfo=UTC) if expires else None,
        )
    )  # fmt: skip


def _mark_calibrated(ctx: Any) -> None:
    from sobres.data.storage.base import ModelVersionRecord

    ctx.storage.models.save(
        ModelVersionRecord("score", "earnings-score", 1, {"version": 1, "weights": {}})
    )
    ctx.storage.models.set_state(
        "score", "earnings-score", 1, "evaluated", {"calibrated": True, "calibration": [{"n": 1}]}
    )


def test_owner_actions(cli: Cli, make_context: Callable[..., Any]) -> None:
    """Scenarios: EO10 No calibration table means no actionable candidate; OP2 Terminal-only
    owner actions.

    Promote and threshold set run from a terminal, record actor and reason, and each write
    exactly one model-change event; the HTTP surface refuses them before any side effect.
    """
    ctx = make_context()
    _mark_calibrated(ctx)
    ctx.storage.models.save(_strategy_record(1))
    ctx.storage.models.set_state(
        "strategy", "pre-earnings-long-call", 1, "evaluated", {"passed": True}
    )

    # an unrecorded threshold keeps a high score from being actionable, calibrated or not
    _seed_recommendation(ctx, 0.90, expires="2030-01-01")
    doc = _json(cli, "options", "recommendations", "--as-of", "2026-09-10")
    (row,) = _rows(doc)
    assert row["state"] == "above_threshold" and row["label"].startswith("research")
    assert doc["actionable"] == 0

    out = _json(
        cli, "options", "threshold", "set", "0.65", "--reason", "top decile", "--actor", "jj"
    )
    assert _rows(out)[0]["actor"] == "jj" and _rows(out)[0]["reason"] == "top decile"
    assert out["parameters"] == {"threshold": 0.65, "threshold_state": "calibrated"}
    events = ctx.storage.models.events()
    assert [(e.action, e.actor, e.reason) for e in events] == [("threshold", "jj", "top decile")]
    doc = _json(cli, "options", "recommendations", "--as-of", "2026-09-10")
    assert _rows(doc)[0]["state"] == "actionable" and doc["actionable"] == 1

    promoted = _json(cli, "options", "promote", "1", "--reason", "passed held-out", "--actor", "jj")
    assert _rows(promoted)[0]["action"] == "promote" and _rows(promoted)[0]["actor"] == "jj"
    assert len(ctx.storage.models.events()) == 2  # one event per owner action, no more
    listing = _json(cli, "options", "models")
    assert listing["promoted"] == {"strategy:pre-earnings-long-call": 1}
    assert [r["action"] for r in _rows(listing) if r["section"] == "event"] == [
        "threshold", "promote",
    ]  # fmt: skip

    # a version that is not evaluated cannot be promoted, and nothing is written
    refused = cli("options", "promote", "9", "--reason", "x")
    assert refused.exit_code == 2 and "does not exist" in refused.stderr
    assert len(ctx.storage.models.events()) == 2
    assert cli("options", "promote", "1").exit_code == 2  # a reason is required


def _strategy_record(version: int) -> Any:
    from sobres.data.storage.base import ModelVersionRecord

    return ModelVersionRecord("strategy", "pre-earnings-long-call", version, {"v": version})


def test_recommendations_history_shows_revisions_and_hides_stale_rows_from_actionable(
    cli: Cli, make_context: Callable[..., Any]
) -> None:
    """Scenario: OP4 Revision, expiry and stale inputs."""
    ctx = make_context()
    _mark_calibrated(ctx)
    ctx.storage.thresholds.set(1, 0.5, actor="jj", reason="r", event_id="e1")
    repo = ctx.storage.recommendations
    repo.publish(_revision("ALFA", 1, "published", expires="2026-09-05"))
    repo.publish(_revision("ALFA", 2, "revised", expires="2026-09-20"))
    repo.transition("ALFA", "2026Q2", "invalidated", reason="required quote went stale")
    doc = _json(
        cli, "options", "recommendations", "--history", "--ticker", "alfa", "--as-of", "2026-09-10"
    )
    assert [r["revision"] for r in _rows(doc)] == [1, 2, 3]
    assert [r["state"] for r in _rows(doc)] == ["superseded", "superseded", "invalidated"]
    assert [r["status"] for r in _rows(doc)] == ["published", "revised", "invalidated"]
    assert _rows(doc)[2]["reason"] == "required quote went stale"
    assert doc["actionable"] == 0
    current = _json(cli, "options", "recommendations", "--as-of", "2026-09-10")
    assert [r["revision"] for r in _rows(current)] == [3]
    # a published row read after its expiry is expired whatever its stored status says
    repo.publish(_revision("BRVO", 1, "published", expires="2026-09-05"))
    late = _json(cli, "options", "recommendations", "--as-of", "2026-09-10", "--ticker", "BRVO")
    assert _rows(late)[0]["state"] == "expired" and late["actionable"] == 0
    early = _json(cli, "options", "recommendations", "--as-of", "2026-09-01", "--ticker", "BRVO")
    assert _rows(early)[0]["state"] == "actionable" and early["actionable"] == 1
    empty = _json(cli, "options", "recommendations", "--ticker", "ZZZZ")
    assert _rows(empty) == [] and any("no recommendations are stored" in n for n in empty["notes"])


def _revision(ticker: str, revision: int, status: str, *, expires: str) -> Any:
    from datetime import UTC, datetime

    from sobres.data.storage.base import RecommendationRevisionRecord

    return RecommendationRevisionRecord(
        ticker, "2026Q2", revision, status,
        {"ticker": ticker, "score": 0.8}, f"art-{revision}", f"sum-{ticker}-{revision}",
        expires_at=datetime.fromisoformat(expires).replace(tzinfo=UTC),
    )  # fmt: skip


RECORD = (
    "options", "position", "record", "ALFA", "--quarter", "2026Q2", "--contract",
    "ALFA260918C00105000", "--contracts", "2", "--entry", "2026-09-01", "--entry-price", "3.10",
    "--exit-by", "2026-09-15", "--commission", "1.30",
)  # fmt: skip


def test_positions_are_marked_by_hand_and_overdue_ones_keep_using_capacity(cli: Cli) -> None:
    """Scenario: EO8 Exit deadline without confirmation."""
    empty = _json(cli, "options", "position", "list")
    assert _rows(empty) == [] and any("no paper positions marked" in n for n in empty["notes"])

    recorded = _json(cli, *RECORD, "--actor", "jj")
    (row,) = _rows(recorded)
    assert row["committed"] == 2 * 3.10 * 100 + 1.30 and row["status"] in ("open", "overdue")
    assert row["actor"] == "jj" and any("no order was sent" in n for n in recorded["notes"])

    before = _json(cli, "options", "position", "list", "--as-of", "2026-09-10")
    assert _rows(before)[0]["status"] == "open" and before["overdue"] == 0
    after = _json(cli, "options", "position", "list", "--as-of", "2026-09-16")
    assert _rows(after)[0]["status"] == "overdue" and after["overdue"] == 1
    assert after["committed_debit"] == 621.30  # still counted: nothing closed it
    assert any("does not say the account is flat" in n for n in after["notes"])
    assert any("not a broker account" in n for n in after["notes"])

    closed = _json(
        cli, "options", "position", "close", row["id"], "--exit", "2026-09-14",
        "--exit-price", "4.20", "--actor", "jj",
    )  # fmt: skip
    assert _rows(closed)[0]["status"] == "closed"
    assert _rows(closed)[0]["net"] == round(2 * (4.20 - 3.10) * 100 - 1.30, 2)  # 218.70
    final = _json(cli, "options", "position", "list", "--as-of", "2026-09-16")
    assert final["overdue"] == 0 and final["committed_debit"] == 0
    assert _json(cli, "options", "position", "list", "--state", "open")["rows"] == []
    again = cli("options", "position", "close", row["id"], "--exit", "2026-09-14",
                "--exit-price", "4.20")  # fmt: skip
    assert again.exit_code == 2 and "already closed" in again.stderr


def test_position_inputs_are_validated(cli: Cli) -> None:
    bad = cli(*RECORD[:-4], "--exit-by", "2026-08-01")
    assert bad.exit_code == 2 and "cannot precede" in bad.stderr
    missing = cli(
        "options", "position", "close", "nope", "--exit", "2026-09-14", "--exit-price", "1"
    )
    assert missing.exit_code == 2 and "does not exist" in missing.stderr


def test_positions_are_never_created_by_a_scan_or_a_backtest(
    cli: Cli, make_context: Callable[..., Any]
) -> None:
    _json(cli, "options", "scan", "--as-of", "2026-07-24")
    _json(cli, "options", "backtest", "--end", END)
    assert make_context().storage.paper_positions.list() == []


# --- the local journey: scan -> recommendation -> paper position (0018 C3) ---------------------


def test_journey_scan_to_recommendation_to_paper_position(
    cli: Cli, make_context: Callable[..., Any], tmp_path: Path
) -> None:
    """Scenarios: OP3 Publish, promote and roll back; OP4 Revision, expiry and stale inputs;
    OP6 Secret privacy.

    Offline against the fixtures: the sweep saves a strategy version, `evaluate` records the
    owner's rule, `publish` writes artifacts then pointers, `recommendations` shows them,
    `promote` and `promote --rollback` pin evidence and add one event each, and the user marks
    a paper position by hand for a published contract.
    """
    env = {"SOBRES_FRED_API_KEY": "SENTINEL-SECRET-abcdef1234567890", "SOBRES_LOG_LEVEL": "DEBUG"}
    sweep = _json(cli, "options", "sweep", "--end", END, "--resamples", "100", env=env)
    assert sweep["strategy_version"] == 1

    # a version without a verdict cannot be promoted, and nothing is recorded
    early = cli("options", "promote", "1", "--reason", "too soon")
    assert early.exit_code == 2 and "passing evaluation evidence" in early.stderr
    assert make_context().storage.models.events() == []

    failed = _json(
        cli, "options", "evaluate", "1", "--min-heldout-n", "100000", "--reason", "strict rule"
    )
    assert _rows(failed)[0]["passed"] == "no"
    assert cli("options", "promote", "1", "--reason", "x").exit_code == 2
    passed = _json(
        cli, "options", "evaluate", "1", "--min-heldout-n", "1", "--min-heldout-mean", "-1",
        "--reason", "paper-trading rule", "--actor", "jj",
    )  # fmt: skip
    assert _rows(passed)[0]["passed"] == "yes" and _rows(passed)[0]["actor"] == "jj"

    published = _json(cli, "options", "publish", "--as-of", "2026-07-24", env=env)
    rows = _rows(published)
    assert {r["ticker"] for r in rows} == {"ALFA", "BRVO"}  # the two candidates of the scan
    assert {r["revision"] for r in rows} == {1} and {r["action"] for r in rows} == {"published"}
    again = _json(cli, "options", "publish", "--as-of", "2026-07-24")
    assert {r["action"] for r in _rows(again)} == {"unchanged"}  # a re-run adds no revision

    shown = _json(cli, "options", "recommendations", "--as-of", "2026-07-30", env=env)
    by_ticker = {r["ticker"]: r for r in _rows(shown)}
    assert set(by_ticker) == {"ALFA", "BRVO"}
    assert by_ticker["ALFA"]["state"] == "published" and by_ticker["ALFA"]["label"] == "research"
    assert shown["actionable"] == 0  # no calibrated threshold, so nothing is actionable
    late = _json(cli, "options", "recommendations", "--as-of", "2026-08-05")
    assert {r["ticker"]: r["state"] for r in _rows(late)}["ALFA"] == "expired"  # exit_by 08-04

    promoted = _json(cli, "options", "promote", "1", "--reason", "rule met", "--actor", "jj")
    artifact = _rows(promoted)[0]["artifact"]
    assert artifact and (tmp_path / "data" / "artifacts" / "options" / "publications").is_dir()
    ctx = make_context()
    assert [e.action for e in ctx.storage.models.events()] == ["promote"]
    rerun = _json(cli, "options", "sweep", "--end", END, "--resamples", "100")
    assert rerun["strategy_version"] == 1  # retraining over the same data: no new event
    assert len(ctx.storage.models.events()) == 1

    refused = cli("options", "promote", "1", "--rollback", "--reason", "no prior")
    assert refused.exit_code == 2  # the promoted version is not a rollback target
    assert len(ctx.storage.models.events()) == 1

    alfa = by_ticker["ALFA"]
    position = _json(
        cli, "options", "position", "record", "ALFA", "--quarter", alfa["quarter"],
        "--contract", alfa["contract"], "--contracts", "1", "--entry", "2026-07-27",
        "--entry-price", "1.10", "--exit-by", alfa["exit_by"], "--actor", "jj",
    )  # fmt: skip
    assert _rows(position)[0]["contract"] == alfa["contract"]
    listing = _json(cli, "options", "position", "list", "--as-of", "2026-07-28")
    assert [r["ticker"] for r in _rows(listing)] == ["ALFA"]
    assert any("no order was sent" in n for n in position["notes"])

    on_disk = "".join(
        p.read_text(encoding="utf-8")
        for p in (tmp_path / "data" / "artifacts" / "options").rglob("*.json")
    )
    assert "SENTINEL-SECRET" not in on_disk


def test_rollback_returns_to_a_previously_promoted_version(
    cli: Cli, make_context: Callable[..., Any]
) -> None:
    """Scenario: OP3 Publish, promote and roll back."""
    ctx = make_context()
    for version in (1, 2):
        ctx.storage.models.save(_strategy_record(version))
        ctx.storage.models.set_state(
            "strategy", "pre-earnings-long-call", version, "evaluated", {"passed": True}
        )
    for version in (1, 2):
        _json(cli, "options", "promote", str(version), "--reason", f"v{version}", "--actor", "jj")
    back = _json(
        cli, "options", "promote", "1", "--rollback", "--reason", "v2 drifted", "--actor", "jj"
    )
    assert _rows(back)[0]["action"] == "rollback" and _rows(back)[0]["version"] == 1
    listing = _json(cli, "options", "models")
    assert listing["promoted"] == {"strategy:pre-earnings-long-call": 1}
    assert [r["action"] for r in _rows(listing) if r["section"] == "event"] == [
        "promote", "promote", "rollback",
    ]  # fmt: skip
    assert cli("options", "promote", "2", "--rollback", "--reason", "x").exit_code == 0
    assert cli("options", "promote", "2", "--reason", "x").exit_code == 2  # retired, not evaluated


# --- provider rate limiting (0022 C1) ----------------------------------------------------


class YFRateLimitError(Exception):
    """Carries the vendor class name; the shared classifier keys on it."""


class _RefusingYahoo:
    """A yfinance stand-in that throttles the named symbols on every call."""

    def __init__(self, refuse: set[str], venues: dict[str, dict[str, Any]] | None = None) -> None:
        self.refuse = refuse
        self.venues = venues or {}
        self.calls: dict[str, int] = {}

    def history(self, ticker: str, start: date, end: date) -> Any:
        raise AssertionError("universe only reads fundamentals")

    def fundamentals(self, ticker: str) -> dict[str, Any]:
        self.calls[ticker] = self.calls.get(ticker, 0) + 1
        if ticker in self.refuse:
            raise YFRateLimitError("Too Many Requests. Rate limited.")
        info = {"quoteType": "EQUITY", "sector": "Financial Services", "marketCap": 6e10}
        info.update(self.venues.get(ticker, {"exchange": "NYQ", "fullExchangeName": "NYSE"}))
        return info


def _universe_ctx(make_context: Callable[..., Any], source: _RefusingYahoo) -> Any:
    ctx = make_context(sources={"yfinance": source, "options_world": None})
    ctx.sleep = lambda _s: None
    return ctx


def _run_universe(ctx: Any, *tickers: str, market: str = "us") -> Any:
    from sobres.cli.commands.options import OptionsUniverseParams, universe

    return universe(
        OptionsUniverseParams(
            tickers=list(tickers),
            as_of=date(2026, 9, 1),
            diversifier_sector="financials",
            market=market,  # type: ignore[arg-type]
        ),
        ctx,
    )


# --- US-listed universe (0026) -----------------------------------------------------------

_VENUES: dict[str, dict[str, Any]] = {
    "JPM": {"exchange": "NYQ", "fullExchangeName": "NYSE"},
    "SOFI": {"exchange": "NMS", "fullExchangeName": "NasdaqGS"},
    "TCEHY": {"exchange": "PNK", "fullExchangeName": "OTC Markets OTCPK"},
    "NESN.SW": {"exchange": "EBS", "fullExchangeName": "Swiss"},
    "OLD": {"exchange": None},
}


def test_ul5_universe_names_the_venue_and_the_listing_reason(
    make_context: Callable[..., Any],
) -> None:
    """Scenario: UL5 `options universe` names the venue and the listing reason."""
    source = _RefusingYahoo(set(), _VENUES)
    result = _run_universe(_universe_ctx(make_context, source), *_VENUES)
    assert result.columns[:2] == ["ticker", "exchange"]
    by = {r["ticker"]: r for r in result.rows}
    assert by["JPM"]["status"] == "included" and by["JPM"]["exchange"] == "NYQ"
    assert by["SOFI"]["status"] == "included" and by["SOFI"]["exchange"] == "NMS"
    assert (by["TCEHY"]["status"], by["TCEHY"]["reason"]) == ("excluded", "not_us_listed")
    assert by["TCEHY"]["exchange"] == "PNK"
    assert by["NESN.SW"]["reason"] == "not_us_listed" and by["NESN.SW"]["exchange"] == "EBS"
    assert by["OLD"]["status"] == "excluded" and by["OLD"]["reason"] == "listing_unknown"
    assert result.coverage == {"included": 2, "not_us_listed": 2, "listing_unknown": 1}
    assert result.parameters["market"] == "us"
    assert all(source.calls[t] == 1 for t in _VENUES)  # the venue cost no extra read


def test_ul4_market_any_restores_every_venue(make_context: Callable[..., Any]) -> None:
    """Scenario: UL4 `--market any` admits every venue."""
    source = _RefusingYahoo(set(), _VENUES)
    result = _run_universe(_universe_ctx(make_context, source), *_VENUES, market="any")
    assert {r["ticker"] for r in result.rows if r["status"] == "included"} == set(_VENUES)
    assert result.coverage == {"included": 5}
    assert result.parameters["market"] == "any"


def test_ul5_market_default_is_us_in_help_and_in_the_synthetic_world(cli: Cli) -> None:
    """Scenario: UL5 `options universe` names the venue and the listing reason."""
    assert "Default us" in " ".join(cli("options", "universe", "--help").stdout.split())
    doc = _json(cli, "options", "universe", "--as-of", "2026-05-01")
    assert doc["parameters"]["market"] == "us"
    assert {r["exchange"] for r in _rows(doc)} == {"NMS"}
    assert doc["coverage"] == {"included": 3, "sector_excluded": 1}
    scan = _json(cli, "options", "scan", "--as-of", "2026-05-01")
    assert scan["parameters"]["market"] == "us"


def test_universe_degrades_per_name_when_yfinance_refuses(
    make_context: Callable[..., Any],
) -> None:
    """PR10."""
    source = _RefusingYahoo({"BAC"})
    result = _run_universe(_universe_ctx(make_context, source), "JPM", "BAC", "C")
    by = {r["ticker"]: r for r in result.rows}
    assert by["BAC"]["status"] == "unavailable" and by["BAC"]["reason"] == "rate_limited"
    assert by["JPM"]["status"] == "included" and by["C"]["status"] == "included"
    assert result.coverage["rate_limited"] == 1
    assert any(
        "1 name not resolved: rate limited by yfinance after 5 attempts" in n for n in result.notes
    )
    assert source.calls["BAC"] == 5 and source.calls["JPM"] == 1  # never asked again


def test_universe_exits_4_when_every_name_is_refused(make_context: Callable[..., Any]) -> None:
    """PR11."""
    from sobres.core.errors import ProviderError

    source = _RefusingYahoo({"JPM", "BAC"})
    with pytest.raises(ProviderError) as exc:
        _run_universe(_universe_ctx(make_context, source), "JPM", "BAC")
    assert exc.value.exit_code == 4 and "fewer tickers" in str(exc.value)


def test_universe_shares_one_pacer_across_its_loop(make_context: Callable[..., Any]) -> None:
    """PR7: one pacer per provider per context, however many providers are built."""
    ctx = _universe_ctx(make_context, _RefusingYahoo(set()))
    assert ctx.price_provider()._pacer is ctx.price_provider()._pacer
    _run_universe(ctx, "JPM", "BAC", "C")
    assert list(ctx._pacers) == ["yfinance"]


# --- earnings calendar windows (0023) ----------------------------------------------------


class _Recording:
    """Wraps an earnings source and records every ``events`` call."""

    def __init__(self, inner: Any) -> None:
        self._inner = inner
        self.calls: list[tuple[date, date, list[str] | None]] = []
        self.name = inner.name
        self.capabilities = inner.capabilities

    def events(self, start: date, end: date, *, tickers: Any = None) -> Any:
        self.calls.append((start, end, None if tickers is None else list(tickers)))
        return self._inner.events(start, end, tickers=tickers)


def _recorded(make_context: Callable[..., Any]) -> tuple[Any, _Recording]:
    from sobres.data.options.fixture import FixtureEarnings

    ctx = make_context()
    recording = _Recording(FixtureEarnings(ctx._options_world()))
    ctx.sources["earnings"] = recording
    return ctx, recording


def _scan(ctx: Any, **kwargs: Any) -> Any:
    from sobres.cli.commands.options import OptionsScanParams, scan

    return scan(OptionsScanParams(**kwargs), ctx)


def test_scan_fetches_forward_then_history_for_admitted_names_only(
    make_context: Callable[..., Any],
) -> None:
    """EC6: two fetches; the history call names only the names the universe admitted."""
    ctx, recording = _recorded(make_context)
    table = _scan(
        ctx, as_of=date(2026, 7, 24), tickers=["ALFA", "BRVO", "DLTA"], sectors=TECH_ONLY[1]
    )
    assert len(recording.calls) == 2
    (f_start, f_end, f_names), (h_start, h_end, h_names) = recording.calls
    assert (f_start, f_end) == (date(2026, 7, 25), date(2026, 8, 21))
    assert f_names == ["ALFA", "BRVO", "DLTA"]
    assert (h_start, h_end) == (date(2025, 1, 20), date(2026, 7, 24))
    assert h_names == ["ALFA", "BRVO"]  # DLTA is a sector --sectors excludes
    assert table.parameters["history_names"] == 2


def test_backtest_still_makes_one_events_call(make_context: Callable[..., Any]) -> None:
    """EC7."""
    from sobres.cli.commands.options import OptionsBacktestParams, backtest

    ctx, recording = _recorded(make_context)
    backtest(OptionsBacktestParams(end=date(2026, 9, 1)), ctx)
    assert len(recording.calls) == 1


def test_wide_explicit_window_warns_once(
    make_context: Callable[..., Any], caplog: pytest.LogCaptureFixture
) -> None:
    """EC10."""
    import logging

    ctx, _ = _recorded(make_context)
    with caplog.at_level(logging.WARNING):
        _scan(
            ctx,
            as_of=date(2026, 7, 24),
            **{"from": date(2026, 7, 25), "to": date(2026, 10, 31)},
        )
    wide = [
        r
        for r in caplog.records
        if isinstance(r.msg, dict) and r.msg.get("event") == "scan.window.wide"
    ]
    assert len(wide) == 1 and "T-15..T-5" in wide[0].msg["detail"]


def test_scan_header_and_run_record_carry_the_effective_windows(
    make_context: Callable[..., Any],
) -> None:
    """EC11."""
    ctx, _ = _recorded(make_context)
    table = _scan(ctx, as_of=date(2026, 7, 24), tickers=["ALFA"], save_run=True)
    lines = table.header_lines()
    assert "scan window: 2026-07-25 to 2026-08-21 (--horizon-days 28)" in lines
    assert "history: from 2025-01-20 for 1 admitted name" in lines
    p = table.parameters
    assert (p["scan_from"], p["scan_to"], p["scan_window_how"]) == (
        "2026-07-25",
        "2026-08-21",
        "horizon",
    )
    assert (p["history_from"], p["history_names"]) == ("2025-01-20", 1)


def test_full_market_scan_never_shows_the_bare_page_error(
    make_context: Callable[..., Any],
) -> None:
    """EC12: a transport with more than 20 pages fails with the specific guard message."""
    import httpx

    from sobres.core.errors import ProviderError
    from sobres.data.massive import BASE_URL
    from sobres.data.options.massive import MassiveBenzingaEarnings

    rows: list[dict[str, str]] = [{} for _ in range(10_000)]

    def handler(request: httpx.Request) -> httpx.Response:
        more = {"results": rows, "next_url": f"{BASE_URL}/benzinga/v1/earnings?cursor=more"}
        return httpx.Response(200, json=more, request=request)

    ctx = make_context()
    ctx.sources["earnings"] = MassiveBenzingaEarnings(
        "SENTINEL-key", client=httpx.Client(transport=httpx.MockTransport(handler))
    )
    with pytest.raises(ProviderError) as exc:
        _scan(ctx, as_of=date(2026, 9, 29), index="all")  # a full-market scan opts out (0027)
    text = str(exc.value)
    assert exc.value.exit_code == 4
    assert "200,000 rows" in text and "all tickers" in text and "--horizon-days" in text
    assert "has more than 20 pages" not in text


# --- timeouts degrade per name; the index filter (0027) ------------------------------------


class Timeout(Exception):  # noqa: N818 - curl_cffi's class name; the classifier keys on it
    """Stands in for ``curl_cffi.requests.exceptions.Timeout``."""


class _StallingYahoo(_RefusingYahoo):
    """Times out on ``stall`` (as Yahoo does when it throttles by stalling) and fails the
    lookup outright on ``broken``."""

    def __init__(self, stall: set[str], broken: set[str] = frozenset()) -> None:  # type: ignore[assignment]
        super().__init__(set())
        self.stall, self.broken = stall, broken

    def fundamentals(self, ticker: str) -> dict[str, Any]:
        from sobres.core.errors import ProviderError

        if ticker in self.stall:
            self.calls[ticker] = self.calls.get(ticker, 0) + 1
            try:
                raise Timeout("Failed to perform, curl: (28) Operation timed out after 30001 ms")
            except Timeout as exc:  # the live source wraps the vendor error, as here
                raise ProviderError(f"Timeout: {exc}", provider="yfinance") from exc
        if ticker in self.broken:
            self.calls[ticker] = self.calls.get(ticker, 0) + 1
            raise ProviderError("HTTPError: 404 Not Found", provider="yfinance")
        return super().fundamentals(ticker)


def test_rt8_universe_degrades_on_a_timeout_and_on_a_failed_lookup(
    make_context: Callable[..., Any],
) -> None:
    """Scenario: RT8 The universe degrades on timeouts and provider errors per name."""
    source = _StallingYahoo({"BAC"}, {"GONE"})
    result = _run_universe(_universe_ctx(make_context, source), "JPM", "BAC", "GONE", "C")
    by = {r["ticker"]: r for r in result.rows}
    assert (by["BAC"]["status"], by["BAC"]["reason"]) == ("unavailable", "rate_limited")
    assert (by["GONE"]["status"], by["GONE"]["reason"]) == ("unavailable", "provider_error")
    assert by["JPM"]["status"] == "included" and by["C"]["status"] == "included"
    assert result.coverage["rate_limited"] == 1 and result.coverage["provider_error"] == 1
    assert "no_cap_or_sector" not in result.coverage
    assert source.calls["BAC"] == 5 and source.calls["GONE"] == 1  # a 404 is not retried
    assert any("Yahoo throttled or stalled the request" in n for n in result.notes)
    assert any("1 name failed: GONE" in n for n in result.notes)


def test_rt7_universe_with_every_lookup_failed_exits_4(make_context: Callable[..., Any]) -> None:
    """Scenario: RT7 A failure on every name still exits 4."""
    from sobres.core.errors import ProviderError

    with pytest.raises(ProviderError) as exc:
        _run_universe(_universe_ctx(make_context, _StallingYahoo({"JPM"}, {"BAC"})), "JPM", "BAC")
    assert exc.value.exit_code == 4


class _OptionsTimingOut:
    """The synthetic world's options port, except reads for ``fail`` raise what the Massive
    client raises once its retries on a read timeout run out."""

    def __init__(self, world: Any, fail: set[str]) -> None:
        self.world, self.fail = world, fail
        self.name, self.capabilities = world.name, world.capabilities

    def contracts(self, underlying_id: str, as_of: date, **bounds: Any) -> Any:
        from sobres.core.errors import ProviderError

        if underlying_id in self.fail:
            raise ProviderError(
                "options contracts throttled (timeout (ReadTimeout)) on 5 attempts, waited 15s",
                provider="massive",
            )
        return self.world.contracts(underlying_id, as_of, **bounds)

    def eod_quotes(self, contract_ids: Any, session: date, budget: Any) -> Any:
        return self.world.eod_quotes(contract_ids, session, budget)

    def open_interest(self, contract_ids: Any, session: date) -> Any:
        return self.world.open_interest(contract_ids, session)


def test_rt6_scan_with_one_timed_out_name_finishes_and_reports_it(
    make_context: Callable[..., Any],
) -> None:
    """Scenario: RT6 A scan degrades per name."""
    healthy = _scan(make_context(), as_of=date(2026, 7, 24))
    assert "ALFA" in {r["ticker"] for r in healthy.rows} and healthy.skipped == {}
    ctx = make_context()
    ctx.sources["options"] = _OptionsTimingOut(ctx._options_world(), {"ALFA"})
    table = _scan(ctx, as_of=date(2026, 7, 24))
    assert table.skipped == {"ALFA": "provider_error"}
    assert "ALFA" not in {r["ticker"] for r in table.rows}
    assert {r["ticker"] for r in table.rows} == {r["ticker"] for r in healthy.rows} - {"ALFA"}
    assert any(
        n.startswith("1 name skipped after provider errors: ALFA (provider_error")
        for n in table.notes
    )
    assert "skipped: ALFA (provider_error)" in table.header_lines()
    assert any(
        "ALFA (provider_error: massive: options contracts throttled (timeout (ReadTimeout))" in n
        for n in table.notes
    ), "the note carries the provider's error text (#180)"


class _Calendar:
    """An earnings calendar that honors the ticker filter, as the Massive adapter does, and
    records what it was asked."""

    name = "test-calendar"

    def __init__(self, names: list[str], *, honor: bool = True) -> None:
        self.names, self.honor = names, honor
        self.asked: list[list[str] | None] = []

    def events(self, start: date, end: date, *, tickers: Any = None) -> list[Any]:
        from types import SimpleNamespace

        self.asked.append(None if tickers is None else list(tickers))
        wanted = None if tickers is None or not self.honor else set(tickers)
        return [SimpleNamespace(security_id=n) for n in self.names if wanted is None or n in wanted]


_CALENDAR = ["AAPL", "NVDA", "JPM", "XOM", "TCEHY"]


def _index_universe(
    make_context: Callable[..., Any], calendar: _Calendar, **params: Any
) -> tuple[Any, _RefusingYahoo]:
    from sobres.cli.commands.options import OptionsUniverseParams, universe

    yahoo = _RefusingYahoo(set())
    ctx = make_context(sources={"yfinance": yahoo, "options_world": None, "earnings": calendar})
    ctx.sleep = lambda _s: None
    result = universe(OptionsUniverseParams(as_of=date(2026, 9, 1), **params), ctx)
    return result, yahoo


def test_ix1_the_default_index_is_applied_before_any_yahoo_lookup(
    make_context: Callable[..., Any],
) -> None:
    """Scenario: IX1 The default index narrows the universe before any lookup."""
    from sobres.data.indexes import load_index

    ndx = load_index("nasdaq100")
    assert ndx is not None
    for honor in (True, False):  # a calendar that ignores the filter is filtered again
        calendar = _Calendar(_CALENDAR, honor=honor)
        result, yahoo = _index_universe(make_context, calendar)
        assert calendar.asked == [sorted(ndx.tickers)]
        # JPM, XOM and TCEHY never reach Yahoo; the second pass is served from the cache
        assert set(yahoo.calls) == ({"AAPL", "NVDA"} if honor else set())
        assert {r["ticker"] for r in result.rows} == {"AAPL", "NVDA"}
        assert result.parameters["index"] == "nasdaq100"
        assert any(
            n.startswith(f"index nasdaq100: {len(ndx.tickers)} Nasdaq-100") for n in result.notes
        )
        assert any(ndx.as_of.isoformat() in n for n in result.notes)


def test_ix2_index_all_keeps_every_calendar_name(make_context: Callable[..., Any]) -> None:
    """Scenario: IX2 `--index all` keeps today's behavior."""
    calendar = _Calendar(_CALENDAR)
    result, yahoo = _index_universe(make_context, calendar, index="all")
    assert calendar.asked == [None] and set(yahoo.calls) == set(_CALENDAR)
    assert result.parameters["index"] == "all"
    assert not any(n.startswith("index ") for n in result.notes)
    calendar = _Calendar(_CALENDAR)
    result, _ = _index_universe(make_context, calendar, index="sp500")
    assert {r["ticker"] for r in result.rows} == {"AAPL", "NVDA", "JPM", "XOM"}  # not TCEHY


def test_ix4_explicit_tickers_are_not_filtered_by_the_index(
    make_context: Callable[..., Any],
) -> None:
    """Scenario: IX4 `--tickers` is an explicit choice the index does not narrow."""
    calendar = _Calendar(_CALENDAR)
    result, yahoo = _index_universe(make_context, calendar, tickers=["JPM", "XOM"])
    assert calendar.asked == [] and set(yahoo.calls) == {"JPM", "XOM"}
    assert any("--index not applied" in n for n in result.notes)


def test_ix5_index_is_on_every_universe_command_and_defaults_to_nasdaq100(cli: Cli) -> None:
    """Scenario: IX5 `--index` is declared once for every universe-resolving command."""
    for command in ("universe", "scan", "backtest", "sweep", "score"):
        text = " ".join(cli("options", command, "--help").stdout.split())
        assert "--index" in text and "Default nasdaq100" in text, command
    assert cli("options", "universe", "--index", "dow30").exit_code == 2
    scan = _json(cli, "options", "scan", "--as-of", "2026-05-01")
    assert scan["parameters"]["index"] == "nasdaq100"
