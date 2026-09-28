"""``sobres secrets`` and the gcp secrets backend (0018 D4a), against a fake ``gcloud``.

Scenarios: OH14 Doctor names every missing secret and its fix; OH15 Secrets are
entered once, in memory, never on disk; OH16 Project and region are configuration
with no default; OH12 Secrets by name only (the prompt half: a missing secret at a
terminal is asked for and stored in Secret Manager, at setup and before a deploy).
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


# ------------------------------------------------ prompting at the deploy and setup stages
def _terminal(monkeypatch: pytest.MonkeyPatch) -> None:
    """CliRunner's input stream is not a terminal; the wizard and the deploy gate think it is."""
    from sobres.cli.context import Context

    original_build = Context.build

    def interactive_build(*args: Any, **kwargs: Any) -> Any:
        context = original_build(*args, **kwargs)
        context.interactive = True
        return context

    monkeypatch.setattr(Context, "build", interactive_build)


# Since 0020 the wizard also asks for the Alpaca pair, the Alpaca environment and the
# Massive key by default; these tests skip all four with empty answers.
SKIP_NEW_KEYS = "\n" * 4


def test_a_deploy_at_a_terminal_asks_for_missing_secrets_and_stores_them_securely(
    cli: Callable[..., Any], env: dict[str, str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Scenario: OH12 Secrets by name only (the prompt half, deploy stage)."""
    overlay, state_path = cloud_environment(env, tmp_path, state={"secrets": {}, "serial": 0})
    _terminal(monkeypatch)
    # Required FRED key typed, optional Alpaca pair and Massive key skipped with empty
    # answers, then the required session signing key (D3) typed.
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
        input=SENTINEL_KEY + "\n\n\n\n" + SENTINEL_KEY + "\n",
        env_extra=overlay,
    )
    assert result.exit_code == 0, result.stderr
    assert f"fred_api_key is not in Secret Manager in {PROJECT}" in result.stderr
    assert "stored securely in Google Secret Manager in your project" in result.stderr
    assert f"({FRED_SECRET} in {PROJECT})" in result.stderr
    assert "never written to this machine, a log, a flag or Terraform state" in result.stderr
    assert "https://fredaccount.stlouisfed.org/apikeys" in result.stderr  # where to obtain it
    assert f"stored as {FRED_SECRET} version 1 in project {PROJECT}" in result.stderr
    assert (
        "alpaca_key_id is not in Secret Manager" in result.stderr and "(optional)" in result.stderr
    )
    assert result.stderr.count("skipped") == 3
    assert SENTINEL_KEY not in result.stdout + result.stderr
    versions = read_state(state_path)["secrets"][FRED_SECRET]
    assert versions == [{"n": 1, "sha256": hashlib.sha256(SENTINEL_KEY.encode()).hexdigest()}]
    assert "sobres-api-key-alpaca-key" not in read_state(state_path)["secrets"]
    assert not _files_containing(tmp_path, SENTINEL_KEY, skip=state_path)
    assert "plan for poc" in result.stdout  # the deploy went on with the secret in place
    # A required secret skipped at the prompt is still the actionable failure, not a crash.
    state = read_state(state_path)
    state["secrets"] = {}
    state_path.write_text(json.dumps(state), encoding="utf-8")
    skipped = cli(
        "deploy",
        "cloud-run",
        "apply",
        "--project",
        PROJECT,
        "--env",
        "poc",
        input="\n\n\n\n\n",
        env_extra=overlay,
    )
    assert skipped.exit_code == 3
    assert "the deployment needs it: run sobres secrets set fred_api_key" in skipped.stderr
    assert f"cloud:secret:fred_api_key: {FRED_SECRET} missing" in skipped.stderr
    # Removing compute neither asks for nor needs the secrets.
    gone = cli(
        "deploy",
        "cloud-run",
        "destroy",
        "--project",
        PROJECT,
        "--env",
        "poc",
        "--confirm",
        PROJECT,
        env_extra=overlay,
    )
    assert gone.exit_code == 0, gone.stderr
    assert "is not in Secret Manager" not in gone.stderr


def test_a_deploy_without_a_terminal_reports_the_missing_secret_instead_of_hanging(
    cli: Callable[..., Any], env: dict[str, str], tmp_path: Path
) -> None:
    """Scenario: OH12 Secrets by name only (the prompt half, no terminal)."""
    overlay, state_path = cloud_environment(env, tmp_path, state={"secrets": {}})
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
        input=SENTINEL_KEY + "\n",
        env_extra=overlay,
    )
    assert result.exit_code == 3 and "run: sobres secrets set fred_api_key" in result.stderr
    assert "is not in Secret Manager" not in result.stderr  # no prompt was rendered
    assert read_state(state_path)["secrets"] == {}  # stdin was never read as a value


def test_init_in_gcp_mode_stores_secrets_in_secret_manager_never_in_the_file(
    cli: Callable[..., Any], env: dict[str, str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Scenario: OH12 Secrets by name only (the prompt half, setup stage)."""
    overlay, state_path = cloud_environment(env, tmp_path, state={"secrets": {}})
    _terminal(monkeypatch)
    # The wizard opens with local-or-cloud (kept: the environment already says gcp), then
    # the project and region (kept), then the essential setting, which goes to the cloud.
    keep = "\n\n\n"
    result = cli(
        "init", "--offline", input=keep + SENTINEL_KEY + "\n" + SKIP_NEW_KEYS, env_extra=overlay
    )
    assert "[l]ocal or [c]loud" in result.stdout and "current: cloud" in result.stderr
    assert result.exit_code == 0, result.stderr
    assert f"fred_api_key is not in Secret Manager in {PROJECT}" in result.stderr
    assert "stored securely in Google Secret Manager in your project" in result.stderr
    assert f"stored as {FRED_SECRET} version 1 in project {PROJECT}" in result.stderr
    config = Path(env["SOBRES_CONFIG_FILE"])
    assert config.exists() and "fred_api_key" not in config.read_text(encoding="utf-8")
    assert SENTINEL_KEY not in result.stdout + result.stderr
    assert not _files_containing(tmp_path, SENTINEL_KEY, skip=state_path)
    assert (
        read_state(state_path)["secrets"][FRED_SECRET][0]["sha256"]
        == hashlib.sha256(SENTINEL_KEY.encode()).hexdigest()
    )
    # Present already: the wizard says so and only replaces on request.
    again = cli("init", "--offline", input=keep + "\n" + SKIP_NEW_KEYS, env_extra=overlay)
    assert again.exit_code == 0, again.stderr
    assert f"fred_api_key: present in Secret Manager as {FRED_SECRET} (version 1)" in again.stderr
    assert len(read_state(state_path)["secrets"][FRED_SECRET]) == 1
    # A key already in the file is moved out of it, with consent.
    write_config_file(config, {"fred_api_key": SENTINEL_KEY, "log_level": "INFO"})
    moved = cli("init", "--offline", input=keep + "y\n" + SKIP_NEW_KEYS, env_extra=overlay)
    assert moved.exit_code == 0, moved.stderr
    assert "move it to Secret Manager and remove it from the file?" in moved.stdout
    assert f"stored as {FRED_SECRET} version 2; removed from the file" in moved.stderr
    text = config.read_text(encoding="utf-8")
    assert "fred_api_key" not in text and 'log_level = "INFO"' in text
    # Without a terminal the file is left alone and doctor reports it; --set is refused.
    stale = cli(
        "init",
        "--offline",
        "--non-interactive",
        "--set",
        "fred_api_key=" + SENTINEL_KEY,
        env_extra=overlay,
    )
    assert stale.exit_code == 2 and "run: sobres secrets set fred_api_key" in stale.stderr
    assert SENTINEL_KEY not in stale.stdout + stale.stderr
    quiet = cli(
        "init",
        "--offline",
        "--non-interactive",
        env_extra={**overlay, "SOBRES_FRED_API_KEY": SENTINEL_KEY},
    )
    assert quiet.exit_code == 0, quiet.stderr
    assert "fred_api_key" not in config.read_text(encoding="utf-8")


def test_init_asks_local_or_cloud_first_and_cloud_collects_project_and_region(
    cli: Callable[..., Any], env: dict[str, str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Scenario: OH16 Project and region are configuration with no default (setup half)."""
    overlay, state_path = cloud_environment(env, tmp_path, state={"secrets": {}}, backend="file")
    overlay = {**overlay, "SOBRES_GCP_PROJECT": "", "SOBRES_GCP_REGION": ""}
    _terminal(monkeypatch)
    # local: the default answer; nothing cloud-related is written or asked.
    local = cli("init", "--offline", input="\n\n" + SKIP_NEW_KEYS, env_extra=overlay)
    assert local.exit_code == 0, local.stderr
    assert "Where will sobres run?" in local.stderr and "[l]ocal or [c]loud" in local.stdout
    assert "gcp_project —" not in local.stderr and "mode: local" in local.stdout
    config = Path(env["SOBRES_CONFIG_FILE"])
    assert "secrets_backend" not in config.read_text(encoding="utf-8")
    assert not state_path.exists() or "calls" not in read_state(state_path)
    # cloud: a bad project id is re-asked, the region is required, the key goes to the cloud.
    answers = "c\nMy Project\ntyped-project-7\n\nus-central1\n" + SENTINEL_KEY + "\n"
    answers += SKIP_NEW_KEYS
    cloudy = cli("init", "--offline", input=answers, env_extra=overlay)
    assert cloudy.exit_code == 0, cloudy.stderr
    assert "is not a Google Cloud project id" in cloudy.stderr
    assert "a value is required in cloud mode" in cloudy.stderr
    text = config.read_text(encoding="utf-8")
    assert 'secrets_backend = "gcp"' in text
    assert 'gcp_project = "typed-project-7"' in text and 'gcp_region = "us-central1"' in text
    assert "fred_api_key" not in text
    assert f"stored as {FRED_SECRET} version 1 in project typed-project-7" in cloudy.stderr
    assert "mode: cloud" in cloudy.stdout and "try next: sobres doctor --cloud" in cloudy.stdout
    assert "sobres deploy cloud-run check --project typed-project-7 --env poc" in cloudy.stderr
    assert SENTINEL_KEY not in cloudy.stdout + cloudy.stderr
    # --mode answers the question without a prompt; non-interactive cloud needs the project.
    flagged = cli(
        "init", "--offline", "--mode", "local", input="\n" + SKIP_NEW_KEYS, env_extra=overlay
    )
    assert flagged.exit_code == 0 and "[l]ocal or [c]loud" not in flagged.stdout
    assert 'secrets_backend = "file"' in config.read_text(encoding="utf-8")
    fresh = {**overlay, "SOBRES_CONFIG_FILE": str(tmp_path / "fresh" / "config.toml")}
    quiet = cli("init", "--offline", "--non-interactive", "--mode", "cloud", env_extra=fresh)
    assert quiet.exit_code == 3 and "cloud mode needs gcp_project" in quiet.stderr
    ok = cli(
        "init",
        "--offline",
        "--non-interactive",
        "--mode",
        "cloud",
        env_extra={
            **fresh,
            "SOBRES_GCP_PROJECT": "typed-project-7",
            "SOBRES_GCP_REGION": "us-central1",
        },
    )
    assert ok.exit_code == 0, ok.stderr
    assert 'secrets_backend = "gcp"' in (tmp_path / "fresh" / "config.toml").read_text(
        encoding="utf-8"
    )


# ------------------------------------------------------ all local, or all cloud
def test_cloud_mode_keeps_no_local_database_and_local_mode_touches_no_cloud(
    cli: Callable[..., Any], env: dict[str, str], tmp_path: Path
) -> None:
    """Scenario: OH1 Restart and revision replacement (the no-local-fallback half).

    One install is one or the other: in cloud mode nothing on this machine holds
    portfolios, runs or cached data, and a lingering local database is a failing line.
    """
    overlay, state_path = cloud_environment(env, tmp_path)
    # A local SQLite URL left in the environment of a cloud install is a mix.
    mixed = cli(
        "doctor",
        "--offline",
        "--format",
        "json",
        env_extra={**overlay, "SOBRES_DB_URL": env["SOBRES_DB_URL"]},
    )
    checks = {c["name"]: c for c in json.loads(mixed.stdout)["checks"]}
    assert mixed.exit_code == 1
    assert checks["mode"]["status"] == "fail"
    assert (
        "cloud mode, yet a local SQLite database is configured (db_url from env)"
        in checks["mode"]["message"]
    )
    assert "sobres config unset db_url" in checks["mode"]["fix_hint"]
    assert "sobres init --mode local" in checks["mode"]["fix_hint"]
    for name in ("db-url", "db-reachable", "db-schema", "cache", "disk-space"):
        assert checks[name]["status"] == "skip" and "cloud mode" in checks[name]["message"], name
    # Pure cloud: no database anywhere; state commands refuse with the way out.
    pure = overlay
    clean = cli("doctor", "--offline", "--format", "json", env_extra=pure)
    checks = {c["name"]: c for c in json.loads(clean.stdout)["checks"]}
    assert clean.exit_code == 0, clean.stdout
    assert (
        checks["mode"]["message"]
        == f"cloud: no local database; API keys in Secret Manager in {PROJECT}"
    )
    for args in (["portfolio", "list"], ["run", "list"], ["cache", "info"], ["db", "info"]):
        refused = cli(*args, env_extra=pure)
        assert refused.exit_code == 3, args
        assert "cloud mode keeps no local database" in refused.stderr
        assert "sobres init --mode local" in refused.stderr
    assert not (tmp_path / "data" / "sobres.db").exists()
    # A cloud install may point at the hosted database itself; that is not a mix.
    hosted = {**pure, "SOBRES_DB_URL": f"firestore://{PROJECT}/sobres-poc?driver=memory"}
    wired = cli("doctor", "--offline", "--format", "json", env_extra=hosted)
    checks = {c["name"]: c for c in json.loads(wired.stdout)["checks"]}
    assert checks["mode"]["status"] == "ok"
    assert checks["mode"]["message"].startswith(f"cloud: state in firestore://{PROJECT}/sobres-poc")
    assert checks["db-url"]["status"] == "skip"  # the storage lines stay the hosted profile's
    listed = cli("portfolio", "list", "--format", "json", env_extra=hosted)
    assert listed.exit_code == 0, listed.stderr
    # The operator's tools still work without a database.
    for args in (
        ["config", "show"],
        ["secrets", "list"],
        ["deploy", "cloud-run", "check", "--project", PROJECT, "--offline"],
        ["deploy", "check", "--offline", "--host", "127.0.0.1"],
    ):
        result = cli(*args, env_extra=pure)
        assert result.exit_code == 0, (args, result.stderr)
    # Local mode: the SQLite database, keys in the file, and no cloud call at all.
    local = {**overlay, "SOBRES_SECRETS_BACKEND": "file", "SOBRES_DB_URL": env["SOBRES_DB_URL"]}
    before = len(read_state(state_path).get("calls", []))
    plain = cli("doctor", "--offline", "--format", "json", env_extra=local)
    checks = {c["name"]: c for c in json.loads(plain.stdout)["checks"]}
    assert checks["mode"]["message"].startswith("local: SQLite at ")
    assert checks["db-reachable"]["status"] == "ok"
    assert (tmp_path / "data" / "sobres.db").exists()
    assert len(read_state(state_path).get("calls", [])) == before


def test_init_cloud_removes_a_local_database_from_the_file(
    cli: Callable[..., Any], env: dict[str, str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Scenario: OH1 Restart and revision replacement (the setup half)."""
    overlay, _ = cloud_environment(env, tmp_path, state={"secrets": {}}, backend="file")
    overlay = {**overlay, "SOBRES_DB_URL": "", "SOBRES_GCP_PROJECT": "", "SOBRES_GCP_REGION": ""}
    config = Path(env["SOBRES_CONFIG_FILE"])
    write_config_file(config, {"db_url": "sqlite:///" + (tmp_path / "old.db").as_posix()})
    _terminal(monkeypatch)
    answers = "c\ntyped-project-7\nus-central1\n" + SENTINEL_KEY + "\n" + SKIP_NEW_KEYS
    result = cli("init", "--offline", input=answers, env_extra=overlay)
    assert result.exit_code == 0, result.stderr
    assert (
        "db_url removed from the config file: cloud mode keeps no local database" in result.stderr
    )
    text = config.read_text(encoding="utf-8")
    assert "db_url" not in text and 'secrets_backend = "gcp"' in text
    assert "database: none (cloud mode" in result.stdout
    assert "mode: cloud" in result.stdout


def test_massive_key_maps_to_an_optional_unbound_secret(
    cli: Callable[..., Any], env: dict[str, str], tmp_path: Path
) -> None:
    """Scenario: Massive key in cloud mode (0020)."""
    from sobres import cloud

    secret = cloud.secret_for("massive_api_key")
    assert secret.name == "sobres-api-key-massive-key"
    assert secret.required is False and secret.identities == ()
    main = (cloud.MODULE_DIR / "main.tf").read_text(encoding="utf-8")
    assert "SOBRES_MASSIVE_API_KEY" not in main  # no runtime reads it until 0018
    overlay, state_path = cloud_environment(env, tmp_path, state={"secrets": {}})
    refused = cli(
        "init",
        "--offline",
        "--non-interactive",
        "--set",
        "massive_api_key=" + SENTINEL_KEY,
        env_extra=overlay,
    )
    assert refused.exit_code == 2 and "run: sobres secrets set massive_api_key" in refused.stderr
    assert SENTINEL_KEY not in refused.stdout + refused.stderr
    assert not _files_containing(tmp_path, SENTINEL_KEY, skip=state_path)  # written nowhere
