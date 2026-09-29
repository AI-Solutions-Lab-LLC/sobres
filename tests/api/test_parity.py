"""Parity: every registered command has an HTTP route and a UI view.

Scenarios: One declaration, three surfaces; One route shape; Parity is tested,
not trusted; Adding a parameter reaches every surface; Types are declared
once; Full coverage; Forms are generated from the registry; Identical results;
Documented; Every CLI capability has a view; Targets.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from sobres.registry import all_commands, command_schema
from tests.invariants.test_every_command import SAMPLE_ARGS

MANIFEST = Path(__file__).resolve().parents[2] / "frontend" / "public" / "manifest.json"


@pytest.fixture(scope="module")
def manifest() -> dict[str, str]:
    return json.loads(MANIFEST.read_text(encoding="utf-8"))["views"]


@pytest.mark.parametrize("command", all_commands(), ids=lambda c: c.name)
def test_every_command_has_a_route(command: Any, api: TestClient) -> None:
    doc = api.get("/api/openapi.json").json()
    assert command.route in doc["paths"], command.name
    assert "post" in doc["paths"][command.route]
    operation = doc["paths"][command.route]["post"]
    assert operation["summary"] == command.help
    body_schema = operation["requestBody"]["content"]["application/json"]["schema"]
    ref = body_schema["$ref"].rsplit("/", 1)[-1]
    properties = doc["components"]["schemas"][ref]["properties"]
    for name, info in command.params.model_fields.items():
        assert (info.alias or name) in properties, f"{command.name} lacks API field {name}"


@pytest.mark.parametrize("command", all_commands(), ids=lambda c: c.name)
def test_every_command_has_a_view(command: Any, manifest: dict[str, str]) -> None:
    key = "doctor.command" if command.name == "doctor" else command.name
    assert key in manifest, f"frontend/public/manifest.json has no view for {command.name}"


def test_manifest_has_the_fixed_views(manifest: dict[str, str]) -> None:
    for view in ("settings", "doctor", "runs", "run", "portfolios", "portfolio", "jobs"):
        assert view in manifest
    assert manifest["run"] == "/runs/:id" and manifest["portfolio"] == "/portfolios/:name"


def test_defaults_are_identical_in_cli_api_and_schema(api: TestClient) -> None:
    doc = api.get("/api/openapi.json").json()
    for command in all_commands():
        ref = doc["paths"][command.route]["post"]["requestBody"]["content"]["application/json"][
            "schema"
        ]["$ref"].rsplit("/", 1)[-1]
        properties = doc["components"]["schemas"][ref]["properties"]
        for field in command_schema(command)["params"]:
            if field["default"] is not None and not field["multiple"]:
                assert properties[field["name"]].get("default") == field["default"], (
                    f"{command.name}.{field['name']}"
                )


def test_commands_endpoint_mirrors_the_registry(api: TestClient) -> None:
    listed = api.get("/api/v1/commands").json()["commands"]
    assert [c["name"] for c in listed] == [c.name for c in all_commands()]
    assert all("route" in c and "params" in c for c in listed)


def _params_from_args(name: str, args: list[str]) -> dict[str, Any]:
    """Turn a CLI sample into the JSON body the API takes (the registry does the parsing)."""
    from sobres.registry import get_command

    cmd = get_command(name)
    fields = cmd.params.model_fields
    positional = [
        n
        for n, f in fields.items()
        if isinstance(f.json_schema_extra, dict) and f.json_schema_extra.get("positional")
    ]
    body: dict[str, Any] = {}
    tokens = list(args[len(name.split(".")) :])
    i = 0
    pos_values: list[str] = []
    while i < len(tokens):
        tok = tokens[i]
        if tok.startswith("--"):
            key = tok[2:].replace("-", "_")
            alias_to_name = {f.alias: n for n, f in fields.items() if f.alias}
            key = alias_to_name.get(key, key)
            if key in fields and fields[key].annotation is bool:
                body[key] = True
                i += 1
                continue
            values = []
            i += 1
            while i < len(tokens) and not tokens[i].startswith("--"):
                values.append(tokens[i])
                i += 1
            body[key] = values if len(values) > 1 else values[0]
            continue
        pos_values.append(tok)
        i += 1
    if positional:
        multi = [n for n in positional if "list" in str(fields[n].annotation)]
        if multi:
            scalars = [n for n in positional if n not in multi]
            for n, v in zip(scalars, pos_values, strict=False):
                body[n] = v
            body[multi[0]] = pos_values[len(scalars) :]
        else:
            for n, v in zip(positional, pos_values, strict=False):
                body[n] = v
    body.pop("format", None)
    return body


COMPARABLE = [
    "cache.info",
    "commands",
    "config.path",
    "config.show",
    "data.factors",
    "data.fx",
    "data.macro",
    "data.prices",
    "db.info",
    "doctor",
    "optimize.risk",
    "options.hedge_sector",
    "options.iv",
    "options.ramp",
    "options.scan",
    "options.universe",
    "portfolio.list",
    "run.list",
    "watchlist.list",
]


@pytest.mark.parametrize("name", COMPARABLE)
def test_identical_results_through_cli_and_api(
    name: str, make_client: Callable[..., TestClient], cli: Callable[..., Any]
) -> None:
    from tests.invariants.test_every_command import ENV, _strip_volatile

    api = make_client(**ENV)  # the same environment on both surfaces

    args = SAMPLE_ARGS[name]
    body = _params_from_args(name, args)
    from sobres.registry import get_command

    via_api = api.post(get_command(name).route, json=body, headers={"X-Test": "1"})
    assert via_api.status_code == 200, via_api.text
    cmd = get_command(name)
    if not cmd.emits_data:  # a message command prints its message; the API wraps it
        via_cli = cli(*args, env_extra=ENV)
        assert via_cli.exit_code == 0, via_cli.stderr
        assert via_api.json()["message"] == via_cli.stdout.strip()
        return
    via_cli = cli(*args, "--format", "json", env_extra=ENV)
    assert via_cli.exit_code == 0, via_cli.stderr
    assert _strip_volatile(json.dumps(via_api.json())) == _strip_volatile(via_cli.stdout)


def test_op1_candidate_evidence_across_surfaces(
    make_client: Callable[..., TestClient], cli: Callable[..., Any]
) -> None:
    """Scenario: OP1 Candidate evidence across surfaces.

    The scan a user reads in the terminal and the one the local API returns for the UI carry
    the same contract, quote, spread, score, components, reasons, research label and
    calibration state; the disclaimer stays out of the machine-readable formats.
    """
    from sobres.cli.render import DISCLAIMER
    from sobres.registry import get_command
    from tests.invariants.test_every_command import ENV, _strip_volatile

    args = SAMPLE_ARGS["options.scan"]
    via_cli = cli(*args, "--format", "json", env_extra=ENV)
    assert via_cli.exit_code == 0, via_cli.stderr
    via_api = make_client(**ENV).post(
        get_command("options.scan").route, json=_params_from_args("options.scan", args)
    )
    assert via_api.status_code == 200, via_api.text
    api_doc, cli_doc = via_api.json(), json.loads(via_cli.stdout)
    assert _strip_volatile(json.dumps(api_doc)) == _strip_volatile(via_cli.stdout)
    assert api_doc["rows"] and api_doc["label"].startswith("research")
    assert api_doc["calibrated"] is False
    assert api_doc["parameters"]["threshold_state"] == "uncalibrated"
    candidate = next(r for r in cli_doc["rows"] if r["score"] is not None)
    for column in (
        "contract", "call_mid", "spread", "spread_pct", "score", "max_debit", "exit_by",
        "c_ramp_count", "c_median_ramp", "c_spread", "c_trend", "status", "label", "reason",
    ):  # fmt: skip
        assert column in candidate
    csv = cli(*args, "--format", "csv", env_extra=ENV)
    assert DISCLAIMER not in csv.stdout and DISCLAIMER not in via_cli.stdout
    table = cli(*args, "--format", "table", env_extra=ENV)
    assert "research only" in table.stdout and DISCLAIMER in table.stdout


def test_owner_actions_are_refused_over_http_and_carry_no_ui_form(
    make_client: Callable[..., TestClient], make_context: Callable[..., Any]
) -> None:
    """Scenario: OP2 Terminal-only owner actions."""
    from sobres.registry import get_command

    client = make_client()
    for name, body in (
        ("options.promote", {"version": 1, "reason": "r"}),
        ("options.threshold.set", {"value": 0.7, "reason": "r"}),
        ("options.evaluate", {"version": 1, "reason": "r"}),
        ("options.publish", {}),
    ):
        cmd = get_command(name)
        assert cmd.terminal_only and command_schema(cmd)["terminal_only"] is True
        response = client.post(cmd.route, json=body)
        assert response.status_code == 400 and "terminal command" in response.text
    assert make_context().storage.models.events() == []  # refused before any side effect
    assert not get_command("options.recommendations").terminal_only
    assert not get_command("options.position.record").terminal_only


OPTIONS_VIEWS = {  # what the Options page renders -> the registry command behind it
    "candidates": "options.scan",
    "models": "options.models",
    "recommendations": "options.recommendations",
    "positions": "options.position.list",
}
OWNER_ONLY = (
    "options.promote",
    "options.threshold.set",
    "options.evaluate",
    "options.publish",
)
UI_FORMS = ("options.position.record", "options.position.close")


def test_options_views_map_to_commands(
    manifest: dict[str, str], api: TestClient, cli: Callable[..., Any]
) -> None:
    """Scenario: OP7 No analysis exists on only one surface.

    Every view of the Options page reads a registry command through its API route; every
    non-terminal options command has a route and a UI view; the two owner-only commands have
    no form. The numbers a view shows are the rows the CLI prints.
    """
    from sobres.registry import get_command
    from tests.invariants.test_every_command import ENV, _strip_volatile

    source = (MANIFEST.parents[1] / "src" / "views" / "OptionsView.tsx").read_text(encoding="utf-8")
    assert manifest["options"] == "/options"
    for view, name in OPTIONS_VIEWS.items():
        assert get_command(name).route in source, f"{view} does not call {name}"
        assert name in manifest
    options = [c for c in all_commands() if c.name.startswith("options.")]
    for cmd in options:
        assert cmd.route in api.get("/api/openapi.json").json()["paths"], cmd.name
        assert cmd.name in manifest, cmd.name  # a route and a view for every non-terminal one
        assert cmd.terminal_only == (cmd.name in OWNER_ONLY)
    for name in UI_FORMS:
        assert not get_command(name).terminal_only and name in manifest
    for name in ("options.recommendations", "options.position.list", "options.models"):
        args = SAMPLE_ARGS[name]
        via_cli = cli(*args, "--format", "json", env_extra=ENV)
        via_api = api.post(get_command(name).route, json=_params_from_args(name, args))
        assert via_cli.exit_code == 0 and via_api.status_code == 200, via_api.text
        assert _strip_volatile(json.dumps(via_api.json())) == _strip_volatile(via_cli.stdout)
