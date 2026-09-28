"""sobres is local-first (0021): no cloud code ships, and a 1.x cloud config still works.

Scenarios: No cloud commands are registered; No cloud extra or dependency ships;
A Firestore URL is refused with the way out; Retired settings in the config file do
not break commands; Retired environment variables are ignored; Doctor names retired
settings; Config unset removes a retired setting; Init asks no local-or-cloud question.
"""

from __future__ import annotations

import importlib.util
import json
import tomllib
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from sobres.cli.commands.doctor import DoctorParams
from sobres.cli.commands.init import InitParams, init
from sobres.cli.context import Context
from sobres.config import resolve
from sobres.core.errors import ConfigurationError
from sobres.data.storage.base import open_storage, registered_backends
from sobres.registry import all_commands
from sobres.settings import RETIRED_SETTINGS, all_settings, retired_setting
from tests.cli.test_init import _interactive, _Wizard

REPO = Path(__file__).resolve().parents[1]

# What a 1.x user in cloud mode had in the file, beside a key that must keep working.
CLOUD_ERA_CONFIG = """\
fred_api_key = "K-FRED"
secrets_backend = "gcp"
gcp_project = "my-research-lab-42"
gcp_region = "us-central1"
auth_allowlist = "me@example.com:owner"
"""
CLOUD_ERA_RETIRED = ["secrets_backend", "gcp_project", "gcp_region", "auth_allowlist"]


def _write_cloud_era_config(env: dict[str, str]) -> Path:
    path = Path(env["SOBRES_CONFIG_FILE"])
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(CLOUD_ERA_CONFIG, encoding="utf-8")
    path.chmod(0o600)
    return path


def test_no_cloud_commands_are_registered(cli: Callable[..., Any]) -> None:
    """Scenario: No cloud commands are registered."""
    names = {c.name for c in all_commands()}
    assert not {n for n in names if n.startswith(("secrets.", "deploy.cloud_run"))}
    # The self-hosted Docker commands (0005) are local and stay.
    assert {"deploy.check", "deploy.compose", "deploy.env", "deploy.health"} <= names
    assert importlib.util.find_spec("sobres.cloud") is None
    assert "cloud" not in DoctorParams.model_fields
    assert "mode" not in InitParams.model_fields
    assert cli("secrets", "list").exit_code == 2
    assert cli("deploy", "cloud-run", "check").exit_code == 2
    assert cli("doctor", "--cloud").exit_code == 2


def test_no_cloud_extra_or_dependency_ships() -> None:
    """Scenario: No cloud extra or dependency ships."""
    project = tomllib.loads((REPO / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    extras = project["optional-dependencies"]
    assert "cloud" not in extras
    assert all(
        "cloud" not in dep and "google" not in dep for deps in extras.values() for dep in deps
    )
    package = json.loads((REPO / "frontend" / "package.json").read_text(encoding="utf-8"))
    assert "firebase" not in package["dependencies"]
    assert registered_backends() == ["sqlite"]


def test_a_firestore_url_is_refused_with_the_way_out(cli: Callable[..., Any]) -> None:
    """Scenario: A Firestore URL is refused with the way out."""
    with pytest.raises(ConfigurationError) as exc:
        open_storage("firestore://my-research-lab-42/sobres")
    assert exc.value.exit_code == 3
    assert "removed in sobres 2.0.0" in exc.value.message
    assert "sobres config unset db_url" in (exc.value.hint or "")
    url = {"SOBRES_DB_URL": "firestore://my-research-lab-42/sobres"}
    result = cli("portfolio", "list", env_extra=url)
    assert result.exit_code == 3
    assert "removed in sobres 2.0.0" in result.stderr
    assert "sobres config unset db_url" in result.stderr
    doctor = json.loads(cli("doctor", "--offline", "--format", "json", env_extra=url).stdout)
    line = next(c for c in doctor["checks"] if c["name"] == "db-url")
    assert line["status"] == "fail" and "sobres config unset db_url" in line["fix_hint"]


def test_retired_settings_in_the_config_file_do_not_break_commands(
    cli: Callable[..., Any], env: dict[str, str]
) -> None:
    """Scenario: Retired settings in the config file do not break commands."""
    path = _write_cloud_era_config(env)
    config = resolve(None, env, path=path)
    assert config.error is None
    assert config.retired_keys == CLOUD_ERA_RETIRED
    assert config.get("fred_api_key") == "K-FRED" and config.source("fred_api_key") == "file"
    shown = cli("config", "show", "--format", "json")
    assert shown.exit_code == 0, shown.stderr
    keys = {row["key"] for row in json.loads(shown.stdout)["rows"]}
    assert "fred_api_key" in keys and not keys & set(RETIRED_SETTINGS)
    listed = cli("portfolio", "list", "--format", "json")
    assert listed.exit_code == 0, listed.stderr
    assert "gcp_project" not in listed.stderr
    # An unknown key that was never a setting is still a configuration error.
    path.write_text(CLOUD_ERA_CONFIG + 'not_a_setting = "x"\n', encoding="utf-8")
    assert resolve(None, env, path=path).error is not None


def test_retired_environment_variables_are_ignored(cli: Callable[..., Any]) -> None:
    """Scenario: Retired environment variables are ignored."""
    old = {
        "SOBRES_SECRETS_BACKEND": "gcp",
        "SOBRES_GCP_PROJECT": "my-research-lab-42",
        "SOBRES_AUTH_BACKEND": "firebase",
    }
    result = cli("portfolio", "list", "--format", "json", env_extra=old)
    assert result.exit_code == 0, result.stderr
    shown = json.loads(cli("config", "show", "--format", "json", env_extra=old).stdout)
    assert not {row["key"] for row in shown["rows"]} & set(RETIRED_SETTINGS)


def test_doctor_names_retired_settings(cli: Callable[..., Any], env: dict[str, str]) -> None:
    """Scenario: Doctor names retired settings."""
    clean = json.loads(cli("doctor", "--offline", "--format", "json").stdout)
    assert next(c for c in clean["checks"] if c["name"] == "retired-settings")["status"] == "ok"
    _write_cloud_era_config(env)
    result = cli("doctor", "--offline", "--format", "json")
    report = json.loads(result.stdout)
    line = next(c for c in report["checks"] if c["name"] == "retired-settings")
    assert line["status"] == "warn"
    for key in CLOUD_ERA_RETIRED:
        assert f"{key} (removed in 2.0.0)" in line["message"]
        assert f"sobres config unset {key}" in line["fix_hint"]
    assert next(c for c in report["checks"] if c["name"] == "config-file")["status"] == "ok"


def test_config_unset_removes_a_retired_setting(
    cli: Callable[..., Any], env: dict[str, str]
) -> None:
    """Scenario: Config unset removes a retired setting."""
    path = _write_cloud_era_config(env)
    for key in CLOUD_ERA_RETIRED:
        assert retired_setting(key) == "2.0.0"
        result = cli("config", "unset", key)
        assert result.exit_code == 0, result.stderr
        assert f"{key} removed from" in result.stdout
    values = tomllib.loads(path.read_text(encoding="utf-8"))
    assert values == {"fred_api_key": "K-FRED"}
    assert resolve(None, env, path=path).retired_keys == []
    assert cli("config", "unset", "not_a_setting").exit_code == 3


def test_init_asks_no_local_or_cloud_question(
    make_context: Callable[..., Context], cli: Callable[..., Any]
) -> None:
    """Scenario: Init asks no local-or-cloud question."""
    wizard = _Wizard({}, {})
    ctx = _interactive(make_context, wizard)
    report = init(InitParams(offline=True, advanced=True), ctx)
    assert report.exit_code == 0
    assert not any("cloud" in q.lower() for q in wizard.seen)
    walked = [q for q in wizard.seen if any(q.strip().startswith(s.key) for s in all_settings())]
    assert [q.strip().split(" ")[0] for q in walked] == [s.key for s in all_settings()]
    assert not set(RETIRED_SETTINGS) & {s.key for s in all_settings()}
    assert cli("init", "--mode", "local", "--non-interactive").exit_code == 2
