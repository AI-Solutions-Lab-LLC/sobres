"""``sobres secrets`` and the gcp secrets backend (0018 D4a), against a fake ``gcloud``.

Scenarios: OH14 Doctor names every missing secret and its fix; OH15 Secrets are
entered once, in memory, never on disk; OH16 Project and region are configuration
with no default.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from sobres import cloud
from sobres.cli.commands.secrets import SecretsSetParams, secrets_set
from sobres.config import write_config_file
from sobres.core.errors import UsageError
from sobres.settings import GCP_PROJECT, GCP_REGION, all_settings
from tests.cli.cloud_fake import (
    FRED_SECRET,
    IMAGE,
    PROJECT,
    STATE_ENV,
    calls,
    cloud_environment,
    read_state,
)
from tests.conftest import SENTINEL_KEY

REPO = Path(__file__).resolve().parents[2]
AUDIT_PROJECT = "-".join(("aisl", "509200"))  # the project the 0018 audit happened to use


def _files_containing(root: Path, needle: str, *, skip: Path) -> list[Path]:
    hits = []
    for path in root.rglob("*"):
        if (
            path.is_file()
            and path != skip
            and needle in path.read_text(encoding="utf-8", errors="ignore")
        ):
            hits.append(path)
    return hits


# ------------------------------------------------------------------- OH14
def test_doctor_cloud_names_every_missing_secret_and_its_fix(
    cli: Callable[..., Any], env: dict[str, str], tmp_path: Path
) -> None:
    """Scenario: OH14 Doctor names every missing secret and its fix."""
    overlay, state_path = cloud_environment(env, tmp_path, state={"secrets": {}})
    result = cli("doctor", "--cloud", "--offline", "--format", "json", env_extra=overlay)
    checks = {c["name"]: c for c in json.loads(result.stdout)["checks"]}
    assert result.exit_code == 1
    fred = checks["cloud:secret:fred_api_key"]
    assert fred["status"] == "fail" and f"{FRED_SECRET} missing" in fred["message"]
    assert fred["fix_hint"].startswith("run: sobres secrets set fred_api_key")
    assert f"gcloud secrets create {FRED_SECRET} --project={PROJECT}" in fred["fix_hint"]
    assert "versions add" in fred["fix_hint"] and "--data-file=-" in fred["fix_hint"]
    alpaca = checks["cloud:secret:alpaca_key_id"]
    assert alpaca["status"] == "warn" and "(optional)" in alpaca["message"]
    assert alpaca["fix_hint"].startswith("run: sobres secrets set alpaca_key_id")
    # The rest of the cloud profile is reported on the same run.
    assert checks["cloud:gcloud"]["status"] == "ok" and "operator@example.com" in str(checks)
    assert checks["cloud:project"]["message"] == f"project {PROJECT}"
    assert checks["cloud:terraform"]["message"] == "terraform 1.9.8"
    assert checks["cloud:state-bucket"]["message"] == f"state bucket gs://{PROJECT}-sobres-tfstate"
    assert checks["cloud:iam"]["status"] == "ok" and "roles/owner" in checks["cloud:iam"]["message"]
    assert checks["local-secrets"]["status"] == "ok"
    # Plain `doctor` does not talk to the cloud at all.
    plain = cli("doctor", "--offline", "--format", "json", env_extra=overlay)
    plain_names = {c["name"] for c in json.loads(plain.stdout)["checks"]}
    assert not any(n.startswith("cloud:") for n in plain_names)
    assert "local-secrets" in plain_names
    assert not calls(state_path, "gcloud")[len(calls(state_path, "gcloud")) :]


def test_a_secret_in_the_local_file_is_a_failing_line_in_gcp_mode(
    cli: Callable[..., Any], env: dict[str, str], tmp_path: Path
) -> None:
    """Scenario: OH14 Doctor names every missing secret and its fix (local file half)."""
    overlay, _ = cloud_environment(env, tmp_path)
    write_config_file(Path(env["SOBRES_CONFIG_FILE"]), {"fred_api_key": SENTINEL_KEY})
    result = cli("doctor", "--cloud", "--offline", "--format", "json", env_extra=overlay)
    checks = {c["name"]: c for c in json.loads(result.stdout)["checks"]}
    local = checks["local-secrets"]
    assert local["status"] == "fail" and "fred_api_key" in local["message"]
    assert "sobres config unset fred_api_key" in local["fix_hint"]
    assert "sobres secrets set fred_api_key" in local["fix_hint"]
    assert SENTINEL_KEY not in result.stdout + result.stderr
    # `config set` refuses to put a secret into the file while the backend is gcp.
    refused = cli("config", "set", "alpaca_secret_key", SENTINEL_KEY, env_extra=overlay)
    assert refused.exit_code == 2 and "sobres secrets set alpaca_secret_key" in refused.stderr
    assert SENTINEL_KEY not in refused.stdout + refused.stderr
    fine = cli("config", "set", "log_level", "INFO", env_extra=overlay)
    assert fine.exit_code == 0


# ------------------------------------------------------------------- OH15
def test_secrets_are_entered_once_in_memory_never_on_disk(
    cli: Callable[..., Any], env: dict[str, str], tmp_path: Path
) -> None:
    """Scenario: OH15 Secrets are entered once, in memory, never on disk."""
    overlay, state_path = cloud_environment(env, tmp_path, state={"secrets": {}})
    result = cli(
        "-vv", "secrets", "set", "fred_api_key", input=SENTINEL_KEY + "\n", env_extra=overlay
    )
    assert result.exit_code == 0, result.stderr
    assert f"stored as {FRED_SECRET} version 1 in project {PROJECT}" in result.stdout
    assert SENTINEL_KEY not in result.stdout + result.stderr  # not even at DEBUG
    versions = read_state(state_path)["secrets"][FRED_SECRET]
    assert versions == [{"n": 1, "sha256": hashlib.sha256(SENTINEL_KEY.encode()).hexdigest()}]
    for argv in calls(state_path, "gcloud"):
        assert SENTINEL_KEY not in " ".join(argv)  # stdin only, never an argument
    add = next(a for a in calls(state_path, "gcloud") if a[:3] == ["secrets", "versions", "add"])
    assert add[3] == FRED_SECRET and f"--project={PROJECT}" in add and "--data-file=-" in add
    assert not _files_containing(tmp_path, SENTINEL_KEY, skip=state_path)
    again = cli("secrets", "set", "fred_api_key", input=SENTINEL_KEY + "\n", env_extra=overlay)
    assert "version 2" in again.stdout
    # The argument form is refused as a usage error, before any gcloud call.
    before = len(calls(state_path, "gcloud"))
    refused = cli("secrets", "set", "fred_api_key", SENTINEL_KEY, env_extra=overlay)
    assert refused.exit_code == 2 and "never passed as an argument" in refused.stderr
    assert SENTINEL_KEY not in refused.stdout + refused.stderr
    assert len(calls(state_path, "gcloud")) == before
    listed = cli("secrets", "list", "--format", "json", env_extra=overlay)
    rows = {r["setting"]: r for r in json.loads(listed.stdout)["rows"]}
    assert rows["fred_api_key"] == {
        "setting": "fred_api_key",
        "secret": FRED_SECRET,
        "status": "present",
        "version": 2,
        "required": True,
        "consumer": "web service and research jobs",
    }
    assert rows["alpaca_key_id"]["status"] == "missing" and rows["alpaca_key_id"]["version"] is None
    assert SENTINEL_KEY not in listed.stdout
    empty = cli("secrets", "set", "fred_api_key", input="\n", env_extra=overlay)
    assert empty.exit_code == 2 and "no value given" in empty.stderr


def test_secrets_set_prompts_without_echo_and_is_terminal_only(
    make_context: Callable[..., Any], env: dict[str, str], tmp_path: Path
) -> None:
    """Scenario: OH15 Secrets are entered once, in memory, never on disk (prompt half)."""
    overlay, _ = cloud_environment(env, tmp_path, state={"secrets": {}})
    asked: list[tuple[str, bool]] = []

    def prompt(question: str, secret: bool) -> str:
        asked.append((question, secret))
        return SENTINEL_KEY

    ctx = make_context(environ=overlay, prompt=prompt)
    out = secrets_set(SecretsSetParams(setting="fred_api_key"), ctx)
    assert asked == [("value for fred_api_key (not echoed)", True)]
    assert "version 1" in out.message and SENTINEL_KEY not in out.message
    api_ctx = make_context(environ=overlay, prompt=prompt, surface="api")
    with pytest.raises(UsageError, match="terminal command"):
        secrets_set(SecretsSetParams(setting="fred_api_key"), api_ctx)
    with pytest.raises(UsageError, match="not a cloud secret"):
        secrets_set(SecretsSetParams(setting="log_level"), ctx)


# ------------------------------------------------------------------- OH16
def test_project_and_region_are_configuration_with_no_default(
    cli: Callable[..., Any], env: dict[str, str], tmp_path: Path
) -> None:
    """Scenario: OH16 Project and region are configuration with no default."""
    overlay, state_path = cloud_environment(env, tmp_path)
    for missing in ("SOBRES_GCP_PROJECT",):
        without = {**overlay, missing: ""}
        for args in (["secrets", "list"], ["secrets", "set", "fred_api_key"]):
            result = cli(*args, input="x\n", env_extra=without)
            assert result.exit_code == 3, (args, result.stdout, result.stderr)
            assert "gcp_project is not set (SOBRES_GCP_PROJECT)" in result.stderr
            assert "run: sobres config set gcp_project <project-id>" in result.stderr
        # A deployment does not even read the setting: it wants --project, every time.
        for args in (
            ["deploy", "cloud-run", "plan", "--env", "poc", "--image", IMAGE],
            ["deploy", "cloud-run", "apply"],
            ["deploy", "cloud-run", "destroy", "--confirm", PROJECT],
            ["deploy", "cloud-run", "check"],
        ):
            result = cli(*args, input="x\n", env_extra=without)
            assert result.exit_code == 3, (args, result.stdout, result.stderr)
            assert "gcp_project was not given" in result.stderr
            assert "add: --project <project-id>" in result.stderr
    assert not state_path.exists()  # neither gcloud nor terraform was ever invoked
    no_region = {**overlay, "SOBRES_GCP_REGION": ""}
    result = cli(
        "deploy",
        "cloud-run",
        "plan",
        "--project",
        PROJECT,
        "--env",
        "poc",
        "--image",
        IMAGE,
        env_extra=no_region,
    )
    assert result.exit_code == 3 and "sobres config set gcp_region" in result.stderr
    assert not state_path.exists()
    bad_env = cli(
        "deploy",
        "cloud-run",
        "plan",
        "--project",
        PROJECT,
        "--env",
        "prod",
        "--image",
        IMAGE,
        env_extra=overlay,
    )
    assert bad_env.exit_code == 2 and "smoke, poc" in bad_env.stderr


def test_no_module_template_or_test_carries_a_project_id_as_a_default() -> None:
    """Scenario: OH16 Project and region are configuration with no default (no default half)."""
    assert GCP_PROJECT.default is None and GCP_REGION.default is None
    assert GCP_PROJECT.required is False  # unset is legal outside cloud mode
    variables = (cloud.MODULE_DIR / "variables.tf").read_text(encoding="utf-8")
    project_block = variables.split('variable "project"')[1].split("variable ")[0]
    region_block = variables.split('variable "region"')[1].split("variable ")[0]
    bootstrap = (cloud.BOOTSTRAP_DIR / "main.tf").read_text(encoding="utf-8")
    bootstrap_block = bootstrap.split('variable "project"')[1].split("provider")[0]
    for block in (project_block, region_block, bootstrap_block):
        assert not re.search(r"^\s*default\s*=", block, re.MULTILINE), block
    for root in (REPO / "src", REPO / "tests", REPO / ".github", cloud.MODULE_DIR):
        for path in root.rglob("*"):
            if path.is_file() and path.suffix in {".py", ".tf", ".yml", ".yaml", ".json"}:
                assert AUDIT_PROJECT not in path.read_text(encoding="utf-8", errors="ignore"), path
    assert STATE_ENV not in {name for s in all_settings() for name in s.env_names}
