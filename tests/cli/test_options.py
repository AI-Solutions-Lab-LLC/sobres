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


def _json(cli: Cli, *args: str, env: dict[str, str] | None = None) -> dict[str, Any]:
    result = cli(*args, "--format", "json", env_extra=env)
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
        "options.backtest",
        "options.sweep",
        "options.score",
    }
    for name in names:
        assert get_command(name).example, name
    long = {n for n in names if get_command(n).long_running}
    assert long == {"options.backtest", "options.sweep", "options.score"}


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


def test_universe_admits_a_named_diversifier_sector_and_lists_unknown_names(cli: Cli) -> None:
    doc = _json(
        cli, "options", "universe", "--as-of", "2026-05-01", "--diversifier-sector", "health care",
        "--tickers", "ALFA", "DLTA", "ZZZZ",
    )  # fmt: skip
    by = {r["ticker"]: r for r in _rows(doc)}
    assert by["DLTA"]["status"] == "included" and by["DLTA"]["sector"] == "Health Care"
    assert by["ZZZZ"]["status"] == "unavailable" and by["ZZZZ"]["reason"] == "no_cap_or_sector"
    assert doc["parameters"]["diversifier_sector"] == "Health Care"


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
    assert "diversifier sector none" in line and "threshold 0.60 (uncalibrated)" in line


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
