"""Options provider settings: defaults, validation, doctor, redaction.

Scenarios: OD10 Authentication is distinct from entitlement; OD11 Offline and
live verification have separate gates.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

import pytest

from sobres.cli.context import Context
from sobres.core.errors import ConfigurationError
from tests.conftest import SENTINEL_KEY


def test_od10_defaults_name_massive_and_benzinga(make_context: Callable[..., Context]) -> None:
    """OD10 Authentication is distinct from entitlement: the earnings calendar is a
    separate adapter choice from the options data."""
    ctx = make_context()
    assert ctx.config.get("options_provider") == "massive"
    assert ctx.config.get("earnings_provider") == "massive-benzinga"
    assert ctx.config.get("options_study_start") is None
    assert ctx.config.get("options_request_budget") is None


def test_env_overrides_and_coerces(make_context: Callable[..., Context]) -> None:
    ctx = make_context(
        environ={
            "SOBRES_OPTIONS_REQUEST_BUDGET": "2500",
            "SOBRES_OPTIONS_STUDY_START": "2021-01-04",
        }
    )
    assert ctx.config.get("options_request_budget") == 2500
    assert ctx.config.get("options_study_start") == "2021-01-04"


def test_unknown_provider_is_a_configuration_error(cli: Callable[..., Any]) -> None:
    result = cli("config", "set", "options_provider", "polygon-legacy")
    assert result.exit_code == 3 and "massive" in result.output


def _checks(cli: Callable[..., Any], **env_extra: str) -> dict[str, Any]:
    result = cli("doctor", "--offline", "--format", "json", env_extra=env_extra)
    return {c["name"]: c for c in json.loads(result.stdout)["checks"]}


def test_od11_doctor_flags_a_bad_study_start_and_budget_offline(cli: Callable[..., Any]) -> None:
    """OD11 Offline and live verification have separate gates: the offline doctor
    validates the values without a key or the network."""
    ok = _checks(cli)["options-config"]
    assert ok["status"] == "ok" and "massive_api_key is not set" in ok["message"]
    bad_date = _checks(cli, SOBRES_OPTIONS_STUDY_START="last spring")["options-config"]
    assert bad_date["status"] == "fail" and "options_study_start" in bad_date["fix_hint"]
    bad_budget = _checks(cli, SOBRES_OPTIONS_REQUEST_BUDGET="0")["options-config"]
    assert bad_budget["status"] == "fail" and "options_request_budget" in bad_budget["fix_hint"]


def test_massive_key_is_redacted_in_doctor_and_config(cli: Callable[..., Any]) -> None:
    cli("config", "set", "massive_api_key", SENTINEL_KEY)
    result = cli("doctor", "--offline", "--format", "json")
    shown = cli("config", "show", "--format", "json")
    assert SENTINEL_KEY not in result.stdout and SENTINEL_KEY not in shown.stdout


def test_request_budget_rejects_non_integers(make_context: Callable[..., Context]) -> None:
    with pytest.raises(ConfigurationError):
        make_context(environ={"SOBRES_OPTIONS_REQUEST_BUDGET": "many"}).config.get(
            "options_request_budget"
        )
