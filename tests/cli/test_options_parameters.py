"""Documented defaults and bounds of the options parameters (0018 design 6.2).

Scenarios: EO21 Defaults are documented in help; EO22 Sleeve above the ceiling is refused;
EO7 Cap validation and cash accounting; EO10 No calibration table means no actionable
candidate; OB12 Regime window versus pre-regime training; OB13 Pre-regime training is
opt-in.

Refusals happen at validation, before any fetch: those tests point the run at no fixture
world and no key, so a fetch would exit 3 (configuration) instead of the asserted 2.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import date, timedelta
from typing import Any

import pytest

from sobres.registry import command_schema, get_command

Cli = Callable[..., Any]
END = "2026-09-01"
NO_WORLD = {"SOBRES_FIXTURE_DIR": ""}  # a fetch would fail with exit 3, never 2


def _refused(cli: Cli, *args: str) -> str:
    result = cli("options", *args, env_extra=NO_WORLD)
    assert result.exit_code == 2, result.stderr
    return str(result.stderr)


def _run(cli: Cli, *args: str) -> dict[str, Any]:
    result = cli("options", *args, "--format", "json")
    assert result.exit_code == 0, result.stderr
    return json.loads(result.stdout)  # type: ignore[no-any-return]


# --- sleeve (EO22) -------------------------------------------------------------------


def test_sleeve(cli: Cli) -> None:
    """Scenario: EO22 Sleeve above the ceiling is refused."""
    assert "25%" in _refused(cli, "backtest", "--sleeve", "0.30")
    assert "--allow-large-sleeve" in _refused(cli, "backtest", "--sleeve", "0.30")
    assert "25%" in _refused(cli, "backtest", "--sleeve-usd", "30000", "--account-equity", "100000")
    assert "cannot be used together" in _refused(
        cli, "backtest", "--sleeve", "0.10", "--sleeve-usd", "5000"
    )
    assert "greater than 0" in _refused(cli, "backtest", "--account-equity", "0")
    _refused(cli, "backtest", "--sleeve", "0")
    for command in ("scan", "sweep"):  # the same rule on every command that takes a sleeve
        assert "25%" in _refused(cli, command, "--sleeve", "0.30")


def test_sleeve_default_dollars_and_the_override(cli: Cli) -> None:
    default = _run(cli, "backtest", "--end", END)["parameters"]
    assert (default["sleeve_usd"], default["sleeve_fraction"]) == (5000.0, 0.05)
    assert default["allow_large_sleeve_used"] is False
    dollars = _run(
        cli, "backtest", "--end", END, "--sleeve-usd", "8000", "--account-equity", "50000"
    )
    assert dollars["parameters"]["sleeve_usd"] == 8000.0
    assert dollars["parameters"]["sleeve_fraction"] == pytest.approx(0.16)
    big = cli("options", "backtest", "--end", END, "--sleeve", "0.30", "--allow-large-sleeve",
              "--format", "table")  # fmt: skip
    assert big.exit_code == 0, big.stderr
    line = next(x for x in big.stdout.splitlines() if x.startswith("parameters:"))
    assert "sleeve $30,000 (0.3 of $100,000), --allow-large-sleeve used" in line


# --- per-name cap (EO7) ---------------------------------------------------------------


def test_per_name_cap(cli: Cli) -> None:
    """Scenario: EO7 Cap validation and cash accounting. Validation half."""
    message = _refused(cli, "backtest", "--per-name-cap", "0.12")
    assert "10%" in message and "0.12" in message
    _refused(cli, "backtest", "--per-name-cap", "0")
    _refused(cli, "backtest", "--per-name-cap", "-0.05")
    _refused(cli, "scan", "--per-name-cap", "0.5")
    default = _run(cli, "backtest", "--end", END)
    assert default["parameters"]["per_name_cap"] == 0.05
    at_limit = _run(cli, "backtest", "--end", END, "--per-name-cap", "0.10")
    assert at_limit["parameters"]["per_name_cap"] == 0.10
    sized = lambda d: sum(r["contracts"] for r in d["rows"])  # noqa: E731
    assert sized(at_limit) >= sized(default)  # a bigger cap never buys fewer contracts


# --- training window (OB12, OB13) --------------------------------------------------------


def test_training_window(cli: Cli) -> None:
    """Scenarios: OB12 Regime window versus pre-regime training; OB13 Pre-regime training is
    opt-in."""
    assert "training" in _refused(cli, "backtest", "--training", "whenever")
    assert "regime-start" in _refused(
        cli, "backtest", "--end", "2025-01-01", "--regime-start", "2025-06-01"
    )
    default = _run(cli, "backtest", "--end", END)["parameters"]
    assert (default["training"], default["regime_start"]) == ("current-regime", "2025-01-20")
    forced = _run(cli, "backtest", "--end", END, "--regime-start", "2025-06-01")["parameters"]
    assert forced["regime_start"] == "2025-06-01"
    for command in ("backtest", "sweep", "score"):
        fields = get_command(f"options.{command}").params.model_fields
        assert fields["training"].default == "current-regime"
        assert str(fields["regime_start"].default) == "2025-01-20"
    for command in ("scan",):
        fields = get_command(f"options.{command}").params.model_fields
        assert str(fields["regime_start"].default) == "2025-01-20"


# --- diversifier sector -----------------------------------------------------------------


def test_diversifier_sector(cli: Cli) -> None:
    """0030: --diversifier-sector is a deprecated no-op; every sector is admitted."""
    assert "none or one of" in _refused(cli, "universe", "--diversifier-sector", "Crypto")
    assert "not one of" in _refused(cli, "universe", "--sectors", "Crypto")
    default = _run(cli, "backtest", "--end", END)
    assert default["parameters"]["diversifier_sector"] == "none"
    assert default["parameters"]["sectors"] == "all"
    assert {r["ticker"] for r in default["rows"]} == {"ALFA", "BRVO", "CHLI", "DLTA"}
    assert len(default["rows"]) == 28  # 4 names x 7 quarters
    both = _run(cli, "backtest", "--end", END, "--diversifier-sector", "Health Care")
    assert both["rows"] == default["rows"]
    tech = _run(cli, "backtest", "--end", END, "--sectors", "Information Technology")
    assert {r["ticker"] for r in tech["rows"]} == {"ALFA", "BRVO", "CHLI"}


# --- threshold (EO10) ---------------------------------------------------------------------


def test_threshold(cli: Cli) -> None:
    """Scenario: EO10 No calibration table means no actionable candidate. Parameter half."""
    assert "less than or equal to 1" in _refused(cli, "scan", "--threshold", "1.5")
    _refused(cli, "scan", "--threshold", "-0.1")
    default = _run(cli, "scan", "--as-of", "2026-07-24")
    assert default["threshold"] == 0.60
    assert default["parameters"]["threshold_state"] == "uncalibrated"
    assert (
        "threshold 0.60 (uncalibrated)"
        in cli("options", "scan", "--as-of", "2026-07-24", "--format", "table").stdout
    )
    text = get_command("options.scan").params.model_fields["threshold"].description or ""
    assert "Default 0.60" in text and "uncalibrated" in text


# --- sizing -------------------------------------------------------------------------------


def test_sizing(cli: Cli) -> None:
    assert "sizing" in _refused(cli, "backtest", "--sizing", "martingale")
    assert "0 < k <= 1" in _refused(cli, "backtest", "--kelly-fraction", "0")
    assert "0 < k <= 1" in _refused(cli, "backtest", "--kelly-fraction", "1.5")
    default = _run(cli, "backtest", "--end", END)["parameters"]
    assert (default["sizing"], default["kelly_fraction"]) == ("fixed-cap", 0.25)
    table = cli("options", "backtest", "--end", END, "--sizing", "kelly", "--format", "table")
    line = next(x for x in table.stdout.splitlines() if x.startswith("parameters:"))
    assert "sizing kelly (fraction 0.25)" in line
    full = _run(cli, "backtest", "--end", END, "--sizing", "kelly", "--kelly-fraction", "1")
    assert full["parameters"]["kelly_fraction"] == 1.0


# --- help (EO21) --------------------------------------------------------------------------

SLEEVE_FIELDS = (
    "sleeve", "account_equity", "sleeve_usd", "allow_large_sleeve", "per_name_cap", "sizing",
    "kelly_fraction",
)  # fmt: skip
REGIME_FIELDS = ("training", "regime_start", "diversifier_sector", "market")


@pytest.mark.parametrize(
    ("command", "expected"),
    [
        ("options.backtest", (*SLEEVE_FIELDS, *REGIME_FIELDS)),
        ("options.sweep", (*SLEEVE_FIELDS, *REGIME_FIELDS)),
        ("options.scan", (*SLEEVE_FIELDS, *REGIME_FIELDS, "threshold")),
        ("options.score", REGIME_FIELDS),
        ("options.recommendations", ("threshold",)),
        ("options.universe", ("diversifier_sector", "market")),
    ],
)
def test_help_states_defaults(command: str, expected: tuple[str, ...], cli: Cli) -> None:
    """Scenario: EO21 Defaults are documented in help."""
    schema = {f["name"]: f for f in command_schema(get_command(command))["params"]}
    words = command.split(".")
    help_text = " ".join(cli(*words, "--help").stdout.split())
    for name in expected:
        described = schema[name]["help"]
        assert "Default" in described, f"{command} --{name} does not state its default"
        assert len(described) > 60, f"{command} --{name} gives no reason"
        flag = "--" + name.replace("_", "-")
        assert flag in help_text
        assert " ".join(described.split()[:6]) in help_text  # the description reaches --help
    if "threshold" in expected:
        assert "uncalibrated" in schema["threshold"]["help"]
        assert "Default 0.60" in schema["threshold"]["help"]


def test_help_names_the_specific_defaults(cli: Cli) -> None:
    fields = command_schema(get_command("options.backtest"))["params"]
    by_name = {f["name"]: f for f in fields}
    assert "Default 0.05" in by_name["sleeve"]["help"]
    assert "Default 100000" in by_name["account_equity"]["help"]
    assert (
        "Default 0.05" in by_name["per_name_cap"]["help"]
        and "0.10" in by_name["per_name_cap"]["help"]
    )
    assert "Default current-regime" in by_name["training"]["help"]
    assert "2025-01-20" in by_name["regime_start"]["help"]
    assert "Default none" in by_name["diversifier_sector"]["help"]
    assert "Default us" in by_name["market"]["help"]
    assert "Default fixed-cap" in by_name["sizing"]["help"]
    assert "Default 0.25" in by_name["kelly_fraction"]["help"]
    assert by_name["sleeve"]["default"] == 0.05 and by_name["per_name_cap"]["default"] == 0.05
    assert by_name["sleeve_usd"]["default"] is None


def test_entry_and_exit_windows_are_refused_before_any_fetch(cli: Cli) -> None:
    assert "outside the allowed window T-15..T-5" in _refused(cli, "backtest", "--entry", "T-16")
    assert "outside the allowed window T-15..T-5" in _refused(cli, "scan", "--entry", "T-4")
    assert "not after entry" in _refused(cli, "backtest", "--entry", "T-6", "--exit", "T-6")
    assert "not after entry" in _refused(cli, "scan", "--entry", "T-6", "--exit", "T-8")
    assert "must look like T-10" in _refused(cli, "ramp", "ALFA", "--entry", "ten")
    assert "loss like -50%" in _refused(cli, "backtest", "--stop", "-150%")
    assert "gain like +100%" in _refused(cli, "backtest", "--target", "100%")


# --- scan window (0023 EC8, EC9, B4) ----------------------------------------------------


def test_horizon_days_range_is_a_usage_error(cli: Cli) -> None:
    """EC8: 8 to 60."""
    for value in ("7", "61"):
        message = _refused(cli, "scan", "--horizon-days", value)
        assert "--horizon-days must be 8 to 60" in message, message


def test_from_to_excludes_horizon_days(cli: Cli) -> None:
    message = _refused(
        cli, "scan", "--from", "2026-10-01", "--to", "2026-10-20", "--horizon-days", "25"
    )
    assert "--from/--to excludes --horizon-days" in message


def test_from_requires_to(cli: Cli) -> None:
    assert "--from and --to go together" in _refused(cli, "scan", "--from", "2026-10-01")
    assert "--from and --to go together" in _refused(cli, "scan", "--to", "2026-10-01")
    assert "--to must not be before --from" in _refused(
        cli, "scan", "--from", "2026-10-20", "--to", "2026-10-01"
    )


def test_universe_window_default_matches_scan_horizon() -> None:
    from sobres.cli.commands.options import OptionsScanParams, OptionsUniverseParams
    from sobres.core.options.pipeline import DEFAULT_SCAN_HORIZON_DAYS

    assert OptionsUniverseParams().window_days == DEFAULT_SCAN_HORIZON_DAYS
    first, last, how = OptionsScanParams().window(date(2026, 9, 29))
    assert (first, last, how) == (
        date(2026, 9, 30),
        date(2026, 9, 29) + timedelta(days=DEFAULT_SCAN_HORIZON_DAYS),
        "horizon",
    )
    assert {"horizon_days", "from_date", "to_date"} <= set(OptionsScanParams.model_fields)


def test_the_cli_module_has_no_horizon_constant_of_its_own() -> None:
    from sobres.cli.commands import options

    assert not hasattr(options, "SCAN_HORIZON_DAYS")
