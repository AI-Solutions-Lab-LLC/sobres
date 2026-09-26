"""``sobres deploy cloud-run`` against fake ``terraform`` and ``gcloud`` binaries (0018 D4a).

Scenarios: OH10 Plan then apply the saved plan; OH11 Destroy through the CLI
protects data; OH12 Secrets by name only; OH9 Workload and billing disclosure
(the preflight half); OH7 Deploy and diagnose the actual image (the diagnosis
half); OH13 Runtime access and rotation are independently verified (the
runtime-access half).
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from sobres import cloud
from sobres.cli.commands.cloud_run import CloudRunApplyParams, CloudRunPlanParams, apply, plan
from sobres.core.errors import UsageError
from tests.cli.cloud_fake import (
    ALLOWLIST,
    COMPUTE_RESOURCES,
    DATA_RESOURCES,
    FRED_SECRET,
    IMAGE,
    PROJECT,
    calls,
    cloud_environment,
    read_state,
)
from tests.conftest import SENTINEL_KEY

REPO = Path(__file__).resolve().parents[2]
CI = (REPO / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")


def _workdir(env: dict[str, str], environment: str = "poc") -> Path:
    return Path(env["SOBRES_CONFIG_FILE"]).parent / "terraform" / environment


def _record(env: dict[str, str], environment: str = "poc") -> dict[str, Any]:
    return dict(json.loads((_workdir(env, environment) / "plan.json").read_text(encoding="utf-8")))


# ------------------------------------------------------------------- OH10
def test_plan_then_apply_the_saved_plan(
    cli: Callable[..., Any], env: dict[str, str], tmp_path: Path
) -> None:
    """Scenario: OH10 Plan then apply the saved plan."""
    overlay, state_path = cloud_environment(env, tmp_path, state={"serial": 0})
    # An apply with no saved plan is refused with the fix.
    nothing = cli(
        "deploy", "cloud-run", "apply", "--project", PROJECT, "--env", "poc", env_extra=overlay
    )
    assert nothing.exit_code == 2 and "no saved plan for poc" in nothing.stderr
    assert f"sobres deploy cloud-run plan --project {PROJECT} --env poc" in nothing.stderr
    # plan: prerequisites first, then init against remote state, then a saved plan.
    planned = cli(
        "deploy",
        "cloud-run",
        "plan",
        "--project",
        PROJECT,
        "--env",
        "poc",
        "--image",
        IMAGE,
        env_extra=overlay,
    )
    assert planned.exit_code == 0, planned.stderr
    assert f"plan for poc in {PROJECT} (us-central1): 14 to create" in planned.stdout
    for address in DATA_RESOURCES + COMPUTE_RESOURCES:
        assert f"  create: {address}" in planned.stdout
    assert "saved to" in planned.stdout and "(state serial 0)" in planned.stdout
    assert f"sobres deploy cloud-run apply --project {PROJECT} --env poc" in planned.stdout
    gcloud_calls = calls(state_path, "gcloud")
    tf_calls = calls(state_path, "terraform")
    assert gcloud_calls[0][:2] == ["auth", "list"]
    assert ["projects", "describe", PROJECT, "--format=value(projectId)"] in gcloud_calls
    assert any(c[:3] == ["storage", "buckets", "describe"] for c in gcloud_calls)
    assert tf_calls[0] == ["version", "-json"]  # the pinned range is verified before any plan
    init = next(c for c in tf_calls if c[0] == "init")
    assert f"-backend-config=bucket={PROJECT}-sobres-tfstate" in init
    assert "-backend-config=prefix=envs/poc" in init and "-reconfigure" in init
    plan_call = next(c for c in tf_calls if c[0] == "plan")
    assert "-detailed-exitcode" in plan_call and any(a.startswith("-out=") for a in plan_call)
    assert f"-var=image={IMAGE}" in plan_call and f"-var=project={PROJECT}" in plan_call
    record = _record(env)
    assert record["mode"] == "deploy" and record["applied_at"] is None
    assert sorted(record["changes"]["create"]) == sorted(DATA_RESOURCES + COMPUTE_RESOURCES)
    # The working copy is the shipped module, and the plan sits beside it.
    assert (_workdir(env) / "module" / "main.tf").exists()
    assert not (_workdir(env) / "module" / "bootstrap").exists()
    # apply runs exactly that plan file.
    applied = cli(
        "deploy", "cloud-run", "apply", "--project", PROJECT, "--env", "poc", env_extra=overlay
    )
    assert applied.exit_code == 0, applied.stderr
    assert "applied deploy plan for poc: 14 to create" in applied.stdout
    assert "service_url: https://sobres-poc-web-abc123-uc.a.run.app" in applied.stdout
    apply_call = next(c for c in calls(state_path, "terraform") if c[0] == "apply")
    assert apply_call == ["apply", "-input=false", record["plan_file"]]
    outputs = json.loads((_workdir(env) / "outputs.json").read_text(encoding="utf-8"))
    assert outputs["service_url"].startswith("https://")
    assert set(read_state(state_path)["resources"]) == set(DATA_RESOURCES + COMPUTE_RESOURCES)
    # The same plan cannot be applied twice.
    twice = cli(
        "deploy", "cloud-run", "apply", "--project", PROJECT, "--env", "poc", env_extra=overlay
    )
    assert twice.exit_code == 2 and "already applied" in twice.stderr
    # A stale plan (state moved on since it was written) is refused.
    cli(
        "deploy",
        "cloud-run",
        "plan",
        "--project",
        PROJECT,
        "--env",
        "poc",
        "--image",
        IMAGE,
        env_extra=overlay,
    )
    state = read_state(state_path)
    state["serial"] += 1
    state_path.write_text(json.dumps(state), encoding="utf-8")
    stale = cli(
        "deploy", "cloud-run", "apply", "--project", PROJECT, "--env", "poc", env_extra=overlay
    )
    assert stale.exit_code == 2 and "stale" in stale.stderr and "plan --env poc" in stale.stderr
    assert not any(c[0] == "apply" for c in calls(state_path, "terraform")[-3:])
    # A plan for one environment is never applied to another.
    cli(
        "deploy",
        "cloud-run",
        "plan",
        "--project",
        PROJECT,
        "--env",
        "poc",
        "--image",
        IMAGE,
        env_extra=overlay,
    )
    other = cli(
        "deploy", "cloud-run", "apply", "--project", PROJECT, "--env", "smoke", env_extra=overlay
    )
    assert other.exit_code == 2 and "no saved plan for smoke" in other.stderr


def test_plan_refuses_local_state_floating_tags_and_http(
    cli: Callable[..., Any],
    make_context: Callable[..., Any],
    env: dict[str, str],
    tmp_path: Path,
) -> None:
    """Scenario: OH10 Plan then apply the saved plan (refusals)."""
    overlay, state_path = cloud_environment(env, tmp_path)
    tag = cli(
        "deploy",
        "cloud-run",
        "plan",
        "--project",
        PROJECT,
        "--env",
        "poc",
        "--image",
        "aisolutionslab/sobres:1.1.0",
        env_extra=overlay,
    )
    assert tag.exit_code == 2 and "not pinned by digest" in tag.stderr
    none = cli(
        "deploy", "cloud-run", "plan", "--project", PROJECT, "--env", "poc", env_extra=overlay
    )
    assert none.exit_code == 2 and "needs --image" in none.stderr
    assert not state_path.exists()  # refused before any binary ran
    local = _workdir(env) / "module"
    local.mkdir(parents=True)
    (local / "terraform.tfstate").write_text("{}", encoding="utf-8")
    refused = cli(
        "deploy",
        "cloud-run",
        "plan",
        "--project",
        PROJECT,
        "--env",
        "poc",
        "--image",
        IMAGE,
        env_extra=overlay,
    )
    assert refused.exit_code == 2 and "local Terraform state" in refused.stderr
    assert not any(c[0] in ("init", "plan") for c in calls(state_path, "terraform"))
    api_ctx = make_context(environ=overlay, surface="api")
    with pytest.raises(UsageError, match="terminal command"):
        plan(CloudRunPlanParams(project=PROJECT, env="poc", image=IMAGE), api_ctx)
    with pytest.raises(UsageError, match="terminal command"):
        apply(CloudRunApplyParams(project=PROJECT, env="poc"), api_ctx)


def test_preflight_failures_stop_before_terraform(
    cli: Callable[..., Any], env: dict[str, str], tmp_path: Path
) -> None:
    """Scenario: OH10 Plan then apply the saved plan (prerequisites)."""
    overlay, state_path = cloud_environment(
        env, tmp_path, state={"unauthenticated": True, "terraform_version": "1.5.7", "buckets": []}
    )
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
        env_extra=overlay,
    )
    assert result.exit_code == 3
    assert "cloud:gcloud: gcloud has no active account" in result.stderr
    assert "gcloud auth login" in result.stderr
    assert "terraform 1.5.7 is outside the pinned range" in result.stderr
    assert f"state bucket gs://{PROJECT}-sobres-tfstate is missing" in result.stderr
    assert "bootstrap" in result.stderr and f"-var=project={PROJECT}" in result.stderr
    assert not any(c[0] in ("init", "plan", "apply") for c in calls(state_path, "terraform"))
    # Without the binaries at all, every line still carries its install step. A PATH with
    # nothing on it, not the runner's: CI machines may carry a real gcloud.
    empty_bin = tmp_path / "empty-bin"
    empty_bin.mkdir()
    bare = {**overlay, "PATH": str(empty_bin)}
    check = cli(
        "deploy", "cloud-run", "check", "--project", PROJECT, "--format", "json", env_extra=bare
    )
    checks = {c["name"]: c for c in json.loads(check.stdout)["checks"]}
    assert check.exit_code == 1
    assert "not installed" in checks["cloud:gcloud"]["message"]
    assert "cloud.google.com/sdk" in checks["cloud:gcloud"]["fix_hint"]
    assert "developer.hashicorp.com/terraform/install" in checks["cloud:terraform"]["fix_hint"]


# ------------------------------------------------------------------- OH11
def test_destroy_through_the_cli_protects_data(
    cli: Callable[..., Any], env: dict[str, str], tmp_path: Path
) -> None:
    """Scenario: OH11 Destroy through the CLI protects data."""
    overlay, state_path = cloud_environment(env, tmp_path, state={"serial": 0})
    cli(
        "deploy",
        "cloud-run",
        "plan",
        "--project",
        PROJECT,
        "--env",
        "poc",
        "--image",
        IMAGE,
        env_extra=overlay,
    )
    cli("deploy", "cloud-run", "apply", "--project", PROJECT, "--env", "poc", env_extra=overlay)
    everything = set(DATA_RESOURCES + COMPUTE_RESOURCES)
    assert set(read_state(state_path)["resources"]) == everything
    # No confirmation (non-interactive) → nothing removed; wrong confirmation → nothing removed.
    silent = cli(
        "deploy", "cloud-run", "destroy", "--project", PROJECT, "--env", "poc", env_extra=overlay
    )
    assert silent.exit_code == 2 and "confirmation does not match the project id" in silent.stderr
    wrong = cli(
        "deploy",
        "cloud-run",
        "destroy",
        "--project",
        PROJECT,
        "--env",
        "poc",
        "--confirm",
        "other",
        env_extra=overlay,
    )
    assert wrong.exit_code == 2 and f"type {PROJECT} exactly" in wrong.stderr
    assert set(read_state(state_path)["resources"]) == everything
    # The project id typed back removes compute and leaves every data resource.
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
    for address in COMPUTE_RESOURCES:
        assert f"  delete: {address}" in gone.stdout
    for address in DATA_RESOURCES:
        assert address not in gone.stdout
    assert "artifact bucket, backup bucket, Firestore database and state bucket stay" in gone.stdout
    assert set(read_state(state_path)["resources"]) == set(DATA_RESOURCES)
    again = cli(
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
    assert again.exit_code == 0 and "nothing to destroy in poc" in again.stdout
    # Data goes only with --include-data, a verified export and a second confirmation.
    no_export = cli(
        "deploy",
        "cloud-run",
        "destroy",
        "--project",
        PROJECT,
        "--env",
        "poc",
        "--confirm",
        PROJECT,
        "--include-data",
        env_extra=overlay,
    )
    assert no_export.exit_code == 2 and "--export" in no_export.stderr
    export = tmp_path / "backup.db"
    missing = cli(
        "deploy",
        "cloud-run",
        "destroy",
        "--project",
        PROJECT,
        "--env",
        "poc",
        "--confirm",
        PROJECT,
        "--include-data",
        "--export",
        str(export),
        env_extra=overlay,
    )
    assert missing.exit_code == 2 and "does not exist" in missing.stderr
    export.write_bytes(b"sqlite export bytes")
    second_wrong = cli(
        "deploy",
        "cloud-run",
        "destroy",
        "--project",
        PROJECT,
        "--env",
        "poc",
        "--confirm",
        PROJECT,
        "--include-data",
        "--export",
        str(export),
        "--confirm-data",
        "nope",
        env_extra=overlay,
    )
    assert second_wrong.exit_code == 2 and set(read_state(state_path)["resources"]) == set(
        DATA_RESOURCES
    )
    assert read_state(state_path)["protect_data"] is False  # protection lifted, data untouched
    removed = cli(
        "deploy",
        "cloud-run",
        "destroy",
        "--project",
        PROJECT,
        "--env",
        "poc",
        "--confirm",
        PROJECT,
        "--include-data",
        "--export",
        str(export),
        "--confirm-data",
        PROJECT,
        env_extra=overlay,
    )
    assert removed.exit_code == 0, removed.stderr
    for address in DATA_RESOURCES:
        assert f"  delete: {address}" in removed.stdout
    assert "verified export" in removed.stdout and "sha256" in removed.stdout
    assert read_state(state_path)["resources"] == []
    record = _record(env)
    assert record["mode"] == "destroy" and len(record["export_sha256"]) == 64
    destroy_plan = [c for c in calls(state_path, "terraform") if c[0] == "plan" and "-destroy" in c]
    assert destroy_plan and "-var=protect_data=false" in destroy_plan[-1]
    nothing = cli(
        "deploy",
        "cloud-run",
        "destroy",
        "--project",
        PROJECT,
        "--env",
        "poc",
        "--confirm",
        PROJECT,
        "--include-data",
        "--export",
        str(export),
        "--confirm-data",
        PROJECT,
        env_extra=overlay,
    )
    assert nothing.exit_code == 0 and "nothing left to destroy" in nothing.stdout


# ------------------------------------------------------------------- OH12
def test_secrets_by_name_only(cli: Callable[..., Any], env: dict[str, str], tmp_path: Path) -> None:
    """Scenario: OH12 Secrets by name only."""
    overlay, state_path = cloud_environment(env, tmp_path, state={"secrets": {}, "serial": 0})
    blocked = cli(
        "deploy",
        "cloud-run",
        "plan",
        "--project",
        PROJECT,
        "--env",
        "poc",
        "--image",
        IMAGE,
        env_extra=overlay,
    )
    assert blocked.exit_code == 3
    assert f"cloud:secret:fred_api_key: {FRED_SECRET} missing" in blocked.stderr
    assert f"gcloud secrets create {FRED_SECRET} --project={PROJECT}" in blocked.stderr
    assert (
        f"gcloud secrets versions add {FRED_SECRET} --project={PROJECT} --data-file=-"
        in blocked.stderr
    )
    assert not any(c[0] in ("init", "plan") for c in calls(state_path, "terraform"))
    # The owner adds the value; plan and apply then reference the secret by name only.
    stored = cli("secrets", "set", "fred_api_key", input=SENTINEL_KEY + "\n", env_extra=overlay)
    assert stored.exit_code == 0
    # The session signing key is the other required secret (D3); same path, never a value in argv.
    signing = cli(
        "secrets", "set", "session_signing_key", input=SENTINEL_KEY + "\n", env_extra=overlay
    )
    assert signing.exit_code == 0
    planned = cli(
        "deploy",
        "cloud-run",
        "plan",
        "--project",
        PROJECT,
        "--env",
        "poc",
        "--image",
        IMAGE,
        env_extra=overlay,
    )
    assert planned.exit_code == 0, planned.stderr
    applied = cli(
        "deploy", "cloud-run", "apply", "--project", PROJECT, "--env", "poc", env_extra=overlay
    )
    assert applied.exit_code == 0, applied.stderr
    for argv in calls(state_path, "terraform"):
        joined = " ".join(argv)
        assert SENTINEL_KEY not in joined and "api_key" not in joined.lower()
    for path in (_workdir(env) / "plan.json", _workdir(env) / "outputs.json"):
        assert SENTINEL_KEY not in path.read_text(encoding="utf-8")
    check = cli(
        "deploy", "cloud-run", "check", "--project", PROJECT, "--format", "json", env_extra=overlay
    )
    fred = next(
        c for c in json.loads(check.stdout)["checks"] if c["name"] == "cloud:secret:fred_api_key"
    )
    assert fred["status"] == "ok" and fred["message"] == f"{FRED_SECRET} present (version 1)"
    assert SENTINEL_KEY not in check.stdout


def test_terraform_references_secrets_by_name_and_never_carries_a_value() -> None:
    """Scenario: OH12 Secrets by name only (module half)."""
    main = (cloud.MODULE_DIR / "main.tf").read_text(encoding="utf-8")
    variables = (cloud.MODULE_DIR / "variables.tf").read_text(encoding="utf-8")
    outputs = (
        cloud.MODULE_DIR / "outputs.txt" if False else cloud.MODULE_DIR / "outputs.tf"
    ).read_text(encoding="utf-8")
    assert 'data "google_secret_manager_secret" "runtime"' in main
    assert "secret_key_ref" in main and 'version = "latest"' in main
    assert "roles/secretmanager.secretAccessor" in main
    for secret in cloud.SECRETS:
        assert secret.name in variables  # names are configuration
    assert "sensitive" not in variables  # no variable can carry a credential
    assert "secret_data" not in main and "google_secret_manager_secret_version" not in main
    assert "never values" in outputs
    # Data resources are protected by a variable the CLI flips only with --include-data.
    assert re.search(r"delete_protection_state\s+= var\.protect_data", main)
    assert re.search(r"force_destroy\s+= !var\.protect_data", main)
    assert 'required_version = ">= 1.9.0, < 2.0.0"' in (cloud.MODULE_DIR / "versions.tf").read_text(
        encoding="utf-8"
    )
    assert 'backend "gcs" {}' in (cloud.MODULE_DIR / "versions.tf").read_text(encoding="utf-8")


def test_ci_validates_the_module_without_credentials_and_never_applies() -> None:
    """Scenario: OH12 Secrets by name only (CI half)."""
    assert "terraform fmt -check -recursive" in CI
    assert 'terraform -chdir="$module" validate' in CI and "init -backend=false" in CI
    assert "terraform apply" not in CI and "terraform plan" not in CI


# -------------------------------------------------------------------- OH9
def test_check_discloses_workload_limits_and_cost_assumptions(
    cli: Callable[..., Any], env: dict[str, str], tmp_path: Path
) -> None:
    """Scenario: OH9 Workload and billing disclosure (preflight half)."""
    overlay, _ = cloud_environment(env, tmp_path)
    result = cli(
        "deploy",
        "cloud-run",
        "check",
        "--project",
        PROJECT,
        "--env",
        "smoke",
        "--format",
        "json",
        env_extra=overlay,
    )
    assert result.exit_code == 0, result.stderr
    checks = {c["name"]: c for c in json.loads(result.stdout)["checks"]}
    assert checks["environment"]["message"].startswith(f"smoke in {PROJECT} (us-central1)")
    assert "envs/smoke" in checks["environment"]["message"]
    assert checks["workload:service"]["message"].startswith("1 vCPU, 1 GiB")
    assert "max 1 instance" in checks["workload:service"]["message"]
    assert "30 min timeout" in checks["workload:jobs"]["message"]
    assert checks["billing"]["status"] == "warn"
    assert "billing alerts are not spend caps" in checks["billing"]["message"]
    assert "market data is budgeted separately" in checks["billing"]["message"]
    assert "application quotas cap spend" in checks["billing"]["fix_hint"]
    assert checks["cloud:secret:alpaca_key_id"]["status"] == "warn"  # optional, said so
    strict = cli(
        "deploy", "cloud-run", "check", "--project", PROJECT, "--strict", env_extra=overlay
    )
    assert strict.exit_code == 1
    table = cli("deploy", "cloud-run", "check", "--project", PROJECT, env_extra=overlay)
    assert "workload:service" in table.stdout and "billing" in table.stdout


# ------------------------------------------------------------------- OH16
def test_the_project_is_an_explicit_input_to_every_deployment(
    cli: Callable[..., Any], env: dict[str, str], tmp_path: Path
) -> None:
    """Scenario: OH16 Project and region are configuration with no default (deploy half).

    A deployment never takes its project from a setting, a variable or a file: the
    operator types it on every `deploy cloud-run` command, it is validated as a project
    id, and it must agree with a configured `gcp_project` when one exists.
    """
    overlay, state_path = cloud_environment(env, tmp_path, state={"serial": 0})
    configured = overlay["SOBRES_GCP_PROJECT"]
    assert configured == PROJECT
    for verb in ("check", "plan", "apply", "destroy"):
        args = ["deploy", "cloud-run", verb, "--env", "poc"]
        if verb == "plan":
            args += ["--image", IMAGE]
        result = cli(*args, env_extra=overlay)  # the setting is set, and still not enough
        assert result.exit_code == 3, (verb, result.stderr)
        assert "gcp_project was not given" in result.stderr
        assert "SOBRES_GCP_PROJECT is not consulted" in result.stderr
        assert "--project <project-id>" in result.stderr
    assert read_state(state_path).get("calls", []) == []  # nothing was invoked
    # A project that disagrees with the configured one is refused, not preferred.
    other = cli(
        "deploy", "cloud-run", "check", "--project", "another-project-42", env_extra=overlay
    )
    assert other.exit_code == 2 and "disagrees with the configured gcp_project" in other.stderr
    assert read_state(state_path).get("calls", []) == []
    # A malformed id is refused before anything runs.
    bad = cli("deploy", "cloud-run", "check", "--project", "My Project", env_extra=overlay)
    assert bad.exit_code == 2 and "not a Google Cloud project id" in bad.stderr
    assert read_state(state_path).get("calls", []) == []
    # With no setting at all, the typed project alone drives every check and Terraform call.
    unset = {**overlay, "SOBRES_GCP_PROJECT": ""}
    check = cli(
        "deploy",
        "cloud-run",
        "check",
        "--project",
        "typed-project-7",
        "--format",
        "json",
        env_extra=unset,
    )
    checks = {c["name"]: c for c in json.loads(check.stdout)["checks"]}
    assert checks["cloud:project"]["message"] == "project typed-project-7"
    assert (
        checks["cloud:state-bucket"]["message"]
        == "state bucket gs://typed-project-7-sobres-tfstate"
    )
    assert checks["environment"]["message"].startswith("poc in typed-project-7")
    planned = cli(
        "deploy",
        "cloud-run",
        "plan",
        "--project",
        "typed-project-7",
        "--env",
        "poc",
        "--image",
        IMAGE,
        env_extra=unset,
    )
    assert planned.exit_code == 0, planned.stderr
    plan_call = next(c for c in calls(state_path, "terraform") if c[0] == "plan")
    assert "-var=project=typed-project-7" in plan_call
    init_call = next(c for c in calls(state_path, "terraform") if c[0] == "init")
    assert "-backend-config=bucket=typed-project-7-sobres-tfstate" in init_call
    assert _record(env)["project"] == "typed-project-7"
    # Secrets commands take --project as an override of the setting, under the same rule.
    listed = cli(
        "secrets", "list", "--project", "typed-project-7", "--format", "json", env_extra=unset
    )
    assert listed.exit_code == 0
    clash = cli("secrets", "list", "--project", "typed-project-7", env_extra=overlay)
    assert clash.exit_code == 2 and "disagrees" in clash.stderr


def test_nothing_in_the_package_names_a_project() -> None:
    """Scenario: OH16 Project and region are configuration with no default (package half)."""
    from sobres.settings import GCP_PROJECT

    assert GCP_PROJECT.default is None
    src = REPO / "src" / "sobres"
    project_like = re.compile(r"""["'](?:[a-z][a-z0-9-]{4,28}[a-z0-9])["']""")
    for path in list(src.rglob("*.py")) + list(src.rglob("*.tf")):
        text = path.read_text(encoding="utf-8")
        for match in project_like.finditer(text):
            token = match.group(0).strip("\"'")
            # Identifiers that look like project ids but are not: command and check names,
            # secret names, resource names, labels, region examples.
            assert not token.endswith(("-project", "-prod", "-dev", "-poc-1")), (path, token)
            assert not re.search(r"\d{4,}$", token), (path, token)  # a numeric suffix is the tell
    for path in src.rglob("*.tf"):
        text = path.read_text(encoding="utf-8")
        for block in re.findall(r'variable "project" \{(.*?)\n\}', text, re.S):
            assert not re.search(r"^\s*default\s*=", block, re.M), path
    assert (
        'default = ""'
        not in (cloud.MODULE_DIR / "variables.tf")
        .read_text(encoding="utf-8")
        .split('variable "project"')[1]
        .split("variable ")[0]
    )


# -------------------------------------------------------------- OH7 / OH13
def _deploy(cli: Callable[..., Any], overlay: dict[str, str]) -> None:
    planned = cli(
        "deploy",
        "cloud-run",
        "plan",
        "--project",
        PROJECT,
        "--env",
        "poc",
        "--image",
        IMAGE,
        env_extra=overlay,
    )
    assert planned.exit_code == 0, planned.stderr
    applied = cli(
        "deploy", "cloud-run", "apply", "--project", PROJECT, "--env", "poc", env_extra=overlay
    )
    assert applied.exit_code == 0, applied.stderr


def _checks(cli: Callable[..., Any], overlay: dict[str, str], *extra: str) -> dict[str, Any]:
    result = cli(
        "deploy",
        "cloud-run",
        "check",
        "--project",
        PROJECT,
        "--env",
        "poc",
        "--format",
        "json",
        *extra,
        env_extra=overlay,
    )
    return {c["name"]: c for c in json.loads(result.stdout)["checks"]}


def test_after_an_apply_the_check_diagnoses_the_running_deployment(
    cli: Callable[..., Any],
    env: dict[str, str],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Scenario: OH7 Deploy and diagnose the actual image (the diagnosis half)."""
    overlay, state_path = cloud_environment(env, tmp_path, state={"serial": 0})
    probed: list[str] = []
    monkeypatch.setattr(
        cloud, "probe_health", lambda url: (probed.append(url), (True, "ready, sobres test"))[1]
    )
    # Before any apply every post-deploy line is a skip that says what to run.
    before = _checks(cli, overlay)
    for name in cloud.DEPLOYED_CHECKS:
        assert before[name]["status"] == "skip", name
        assert "no apply recorded for poc" in before[name]["message"]
        assert (
            f"sobres deploy cloud-run plan --project {PROJECT} --env poc" in before[name]["message"]
        )
    _deploy(cli, overlay)
    after = _checks(cli, overlay)
    assert after["deployed:service"]["status"] == "ok"
    assert (
        "sobres-poc-web Ready on sobres-poc-web-00001-abc with the recorded image"
        in after["deployed:service"]["message"]
    )
    assert after["deployed:health"]["status"] == "ok"
    assert probed == ["https://sobres-poc-web-abc123-uc.a.run.app/api/v1/health"]
    assert after["deployed:jobs"]["message"] == "check: no execution yet; scan: no execution yet"
    assert after["deployed:schedules"]["status"] == "ok"
    assert "check: 30 22 * * 1-5 America/New_York" in after["deployed:schedules"]["message"]
    assert (
        after["deployed:drift"]["message"] == "no drift: live resources match the last apply in poc"
    )
    assert (_workdir(env) / "plan.json").exists()
    assert _record(env)["applied_at"] is not None  # drift detection did not disturb the record
    # --offline skips only the probe; `doctor --cloud` shows the same lines from the settings.
    offline = _checks(cli, overlay, "--offline")
    assert offline["deployed:health"]["status"] == "skip"
    doctor = cli("doctor", "--cloud", "--offline", "--format", "json", env_extra=overlay)
    names = {c["name"] for c in json.loads(doctor.stdout)["checks"]}
    assert set(cloud.DEPLOYED_CHECKS) <= names
    # The world drifts: a different image, an unready service, a paused schedule, a failed
    # job, a resource deleted by hand. Each is one actionable line.
    state = read_state(state_path)
    state["image"] = "aisolutionslab/sobres@sha256:" + "cd" * 32
    state["unready"] = True
    state["paused"] = ["sobres-poc-scan"]
    state["executions"] = {"sobres-poc-scan": [{"status": {"failedCount": 1, "succeededCount": 0}}]}
    state["resources"] = [
        r for r in state["resources"] if not r.startswith("google_service_account.jobs")
    ]
    state_path.write_text(json.dumps(state), encoding="utf-8")
    monkeypatch.setattr(cloud, "probe_health", lambda url: (False, "HTTP 503"))
    drifted = _checks(cli, overlay)
    service = drifted["deployed:service"]
    assert service["status"] == "fail" and "the last apply recorded " + IMAGE in service["message"]
    assert f"plan --project {PROJECT} --env poc" in service["fix_hint"]
    assert (
        drifted["deployed:health"]["status"] == "fail"
        and "HTTP 503" in drifted["deployed:health"]["message"]
    )
    assert "gcloud run services logs read sobres-poc-web" in drifted["deployed:health"]["fix_hint"]
    assert drifted["deployed:jobs"]["status"] == "warn"
    assert "sobres-poc-scan last execution failed" in drifted["deployed:jobs"]["message"]
    assert drifted["deployed:schedules"]["status"] == "warn"
    assert "sobres-poc-scan is PAUSED" in drifted["deployed:schedules"]["message"]
    assert "gcloud scheduler jobs resume" in drifted["deployed:schedules"]["fix_hint"]
    drift = drifted["deployed:drift"]
    assert (
        drift["status"] == "warn" and "create: google_service_account.jobs[0]" in drift["message"]
    )
    # After destroy the compute lines say so instead of failing.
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
    torn = _checks(cli, overlay)
    assert torn["deployed:service"]["status"] == "skip"
    assert "compute is not deployed in poc" in torn["deployed:service"]["message"]


def test_runtime_identities_must_hold_secret_access_not_just_the_operator(
    cli: Callable[..., Any], env: dict[str, str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Scenario: OH13 Runtime access and rotation are independently verified
    (the runtime-access half)."""
    overlay, state_path = cloud_environment(env, tmp_path, state={"serial": 0})
    monkeypatch.setattr(cloud, "probe_health", lambda url: (True, "ready"))
    _deploy(cli, overlay)
    good = _checks(cli, overlay)["deployed:secret-access"]
    assert good["status"] == "ok"
    assert (
        "2 runtime identities hold roles/secretmanager.secretAccessor on 2 secrets"
        in good["message"]
    )
    # The operator can read the secret (every preflight line is green) and yet the jobs
    # identity lost its binding: readiness is incomplete until the consumer can read it.
    state = read_state(state_path)
    state["secret_accessors"] = {
        FRED_SECRET: [f"serviceAccount:sobres-poc-web@{PROJECT}.iam.gserviceaccount.com"]
    }
    state_path.write_text(json.dumps(state), encoding="utf-8")
    checks = _checks(cli, overlay)
    assert checks["cloud:secret:fred_api_key"]["status"] == "ok"
    bad = checks["deployed:secret-access"]
    assert bad["status"] == "fail"
    assert f"{FRED_SECRET} for sobres-poc-jobs@{PROJECT}.iam.gserviceaccount.com" in bad["message"]
    assert "the bindings are Terraform's" in bad["fix_hint"]
    strict = cli(
        "deploy", "cloud-run", "check", "--project", PROJECT, "--env", "poc", env_extra=overlay
    )
    assert strict.exit_code == 1


# ------------------------------------------------------------------- OH1 / OH2
def test_the_module_wires_the_service_to_firestore_with_indexes_and_backups() -> None:
    """Scenario: OH1 Restart and revision replacement (the wiring half)."""
    main = (cloud.MODULE_DIR / "main.tf").read_text(encoding="utf-8")
    outputs = (cloud.MODULE_DIR / "outputs.tf").read_text(encoding="utf-8")
    # The runtime opens the Firestore adapter; nothing points at SQLite or a volume.
    assert (
        'SOBRES_DB_URL = "firestore://${var.project}/${google_firestore_database.main.name}"'
        in main
    )
    assert "sqlite" not in main.lower()
    assert 'output "db_url"' in outputs
    # Durability: point-in-time recovery and a daily managed backup schedule, 30 days.
    assert 'point_in_time_recovery_enablement = "POINT_IN_TIME_RECOVERY_ENABLED"' in main
    assert 'resource "google_firestore_backup_schedule" "daily"' in main
    assert 'retention = "2592000s"' in main and "daily_recurrence {}" in main
    # Every composite index the adapter's queries need is declared with the adapter.
    assert 'resource "google_firestore_index" "adapter"' in main
    for collection in (
        "observation",
        "fetch_log",
        "run",
        "job",
        "trade_intent",
        "trade_order",
        "trade_fill",
    ):
        assert f'collection = "{collection}"' in main, collection
    series_index = (
        '[["provider", "ASCENDING"], ["dataset", "ASCENDING"], '
        '["symbol", "ASCENDING"], ["date", "ASCENDING"]]'
    )
    assert series_index in main
    assert '[["state", "ASCENDING"], ["created_at", "ASCENDING"], ["id", "ASCENDING"]]' in main
    # The image the module deploys carries the adapter's SDK.
    dockerfile = (REPO / "Dockerfile").read_text(encoding="utf-8")
    assert "[data,econ,web,otel,cloud]" in dockerfile


def test_firestore_url_opens_the_adapter_and_names_the_missing_sdk(tmp_path: Path) -> None:
    """Scenario: OH2 Scoped adapter conformance (the URL half)."""
    from sobres.core.errors import ConfigurationError
    from sobres.data.storage.adapters import firestore as adapter
    from sobres.data.storage.base import OpenOptions, open_storage, registered_backends

    assert "firestore" in registered_backends()
    target = adapter.parse_url("firestore://typed-project-7/sobres-poc")
    assert (target.project, target.database, target.driver) == (
        "typed-project-7",
        "sobres-poc",
        "google",
    )
    for bad in (
        "firestore:///sobres-poc",
        "firestore://typed-project-7/",
        "firestore://p/d?driver=x",
    ):
        with pytest.raises(ConfigurationError):
            adapter.parse_url(bad)
    store = open_storage("firestore://typed-project-7/sobres-poc?driver=memory", OpenOptions())
    try:
        assert store.location == "firestore://typed-project-7/sobres-poc"
        assert (
            store.backend == "firestore" and store.schema_version() == store.code_schema_version()
        )
        store.kv.set("hello", {"n": 1})
        export = tmp_path / "backup.json"
        store.export_to(export)
        snapshot = json.loads(export.read_text(encoding="utf-8"))
        assert snapshot["backend"] == "firestore" and "kv" in snapshot["collections"]
        assert json.loads(next(iter(snapshot["collections"]["kv"].values()))["value_json"]) == {
            "n": 1
        }
    finally:
        store.close()

    class _NoSdk(adapter.GoogleDocuments):
        def __init__(self, project: str, database: str) -> None:
            raise ConfigurationError("no sdk", hint='run: pip install "sobres[cloud]"')

    original = adapter.GoogleDocuments
    adapter.GoogleDocuments = _NoSdk  # type: ignore[misc]
    try:
        with pytest.raises(ConfigurationError, match="sobres\\[cloud\\]"):
            open_storage("firestore://typed-project-7/sobres-poc", OpenOptions())
    finally:
        adapter.GoogleDocuments = original  # type: ignore[misc]


# --------------------------------------------------------------- OH6 / OH18 (module half)
def test_the_module_wires_managed_sign_in_without_a_credential() -> None:
    """Scenario: OH6 Fresh-browser access and internal-request isolation (the wiring half)."""
    main = (cloud.MODULE_DIR / "main.tf").read_text(encoding="utf-8")
    variables = (cloud.MODULE_DIR / "variables.tf").read_text(encoding="utf-8")
    outputs = (cloud.MODULE_DIR / "outputs.tf").read_text(encoding="utf-8")
    # The hosted runtime is always the managed backend; the allowlist and browser key are
    # configuration passed as variables, the signing key is a Secret Manager name.
    assert 'SOBRES_AUTH_BACKEND     = "firebase"' in main
    assert "SOBRES_AUTH_ALLOWLIST   = var.auth_allowlist" in main
    assert "SOBRES_FIREBASE_WEB_KEY = var.firebase_web_key" in main
    assert "SOBRES_SESSION_SIGNING_KEY = var.secret_names.session_signing_key" in main
    assert 'session_signing_key = "sobres-session-signing-key"' in variables
    assert "identitytoolkit.googleapis.com" in main
    # Only the web identity can read the signing key: the jobs bind runtime_secrets alone.
    assert main.count("for_each = local.web_secrets") == 1
    assert main.count("for_each = var.deploy_compute ? local.web_secrets : {}") == 2
    assert "for_each = local.runtime_secrets" in main
    # The sign-in page must load before anyone has a session: transport is open, the API is not.
    assert 'resource "google_cloud_run_v2_service_iam_member" "public"' in main
    assert 'member   = "allUsers"' in main and 'role     = "roles/run.invoker"' in main
    # The Google provider's OAuth client secret never passes through Terraform.
    assert "google_identity_platform" not in main
    assert "client_secret" not in main and "client_secret" not in variables
    assert 'output "sign_in"' in outputs and "authorize_host" in outputs


def test_plan_refuses_a_compute_tier_nobody_could_sign_into(
    cli: Callable[..., Any], env: dict[str, str], tmp_path: Path
) -> None:
    """Scenario: OH20 Sessions end and never bypass (deploy half)."""
    overlay, state_path = cloud_environment(env, tmp_path, state={"serial": 0})
    overlay["SOBRES_AUTH_ALLOWLIST"] = ""
    blocked = cli(
        "deploy",
        "cloud-run",
        "plan",
        "--project",
        PROJECT,
        "--env",
        "poc",
        "--image",
        IMAGE,
        env_extra=overlay,
    )
    assert blocked.exit_code == 3
    assert "cloud:sign-in" in blocked.stderr and "names nobody" in blocked.stderr
    assert "sobres config set auth_allowlist" in blocked.stderr
    assert not any(c[0] in ("init", "plan") for c in calls(state_path, "terraform"))
    overlay["SOBRES_AUTH_ALLOWLIST"] = ALLOWLIST
    overlay["SOBRES_FIREBASE_WEB_KEY"] = ""
    blocked = cli(
        "deploy",
        "cloud-run",
        "plan",
        "--project",
        PROJECT,
        "--env",
        "poc",
        "--image",
        IMAGE,
        env_extra=overlay,
    )
    assert blocked.exit_code == 3 and "sobres config set firebase_web_key" in blocked.stderr
    # With both set, the plan passes them to Terraform as plain variables.
    overlay["SOBRES_FIREBASE_WEB_KEY"] = "AIzaFakeBrowserKey"
    planned = cli(
        "deploy",
        "cloud-run",
        "plan",
        "--project",
        PROJECT,
        "--env",
        "poc",
        "--image",
        IMAGE,
        env_extra=overlay,
    )
    assert planned.exit_code == 0, planned.stderr
    plan_call = next(c for c in calls(state_path, "terraform") if c[0] == "plan")
    assert f"-var=auth_allowlist={ALLOWLIST}" in plan_call
    assert "-var=firebase_web_key=AIzaFakeBrowserKey" in plan_call
    check = cli(
        "deploy",
        "cloud-run",
        "check",
        "--project",
        PROJECT,
        "--env",
        "poc",
        "--format",
        "json",
        env_extra=overlay,
    )
    sign_in = {c["name"]: c for c in json.loads(check.stdout)["checks"]}["cloud:sign-in"]
    assert sign_in["status"] == "ok" and "2 allowlisted (1 owner)" in sign_in["message"]
    assert "console.firebase.google.com" in sign_in["detail"]["console"]
    # Removing compute neither needs nor asks for the sign-in configuration.
    overlay["SOBRES_AUTH_ALLOWLIST"] = ""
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
