"""``sobres deploy cloud-run`` against fake ``terraform`` and ``gcloud`` binaries (0018 D4a).

Scenarios: OH10 Plan then apply the saved plan; OH11 Destroy through the CLI
protects data; OH12 Secrets by name only; OH9 Workload and billing disclosure
(the preflight half).
"""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from sobres import cloud
from sobres.cli.commands.cloud_run import CloudRunApplyParams, CloudRunPlanParams, apply, plan
from sobres.core.errors import UsageError
from tests.cli.cloud_fake import (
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
    nothing = cli("deploy", "cloud-run", "apply", "--env", "poc", env_extra=overlay)
    assert nothing.exit_code == 2 and "no saved plan for poc" in nothing.stderr
    assert "sobres deploy cloud-run plan --env poc" in nothing.stderr
    # plan: prerequisites first, then init against remote state, then a saved plan.
    planned = cli(
        "deploy", "cloud-run", "plan", "--env", "poc", "--image", IMAGE, env_extra=overlay
    )
    assert planned.exit_code == 0, planned.stderr
    assert f"plan for poc in {PROJECT} (us-central1): 12 to create" in planned.stdout
    for address in DATA_RESOURCES + COMPUTE_RESOURCES:
        assert f"  create: {address}" in planned.stdout
    assert "saved to" in planned.stdout and "(state serial 0)" in planned.stdout
    assert "sobres deploy cloud-run apply --env poc" in planned.stdout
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
    applied = cli("deploy", "cloud-run", "apply", "--env", "poc", env_extra=overlay)
    assert applied.exit_code == 0, applied.stderr
    assert "applied deploy plan for poc: 12 to create" in applied.stdout
    assert "service_url: https://sobres-poc-web-abc123-uc.a.run.app" in applied.stdout
    apply_call = next(c for c in calls(state_path, "terraform") if c[0] == "apply")
    assert apply_call == ["apply", "-input=false", record["plan_file"]]
    outputs = json.loads((_workdir(env) / "outputs.json").read_text(encoding="utf-8"))
    assert outputs["service_url"].startswith("https://")
    assert set(read_state(state_path)["resources"]) == set(DATA_RESOURCES + COMPUTE_RESOURCES)
    # The same plan cannot be applied twice.
    twice = cli("deploy", "cloud-run", "apply", "--env", "poc", env_extra=overlay)
    assert twice.exit_code == 2 and "already applied" in twice.stderr
    # A stale plan (state moved on since it was written) is refused.
    cli("deploy", "cloud-run", "plan", "--env", "poc", "--image", IMAGE, env_extra=overlay)
    state = read_state(state_path)
    state["serial"] += 1
    state_path.write_text(json.dumps(state), encoding="utf-8")
    stale = cli("deploy", "cloud-run", "apply", "--env", "poc", env_extra=overlay)
    assert stale.exit_code == 2 and "stale" in stale.stderr and "plan --env poc" in stale.stderr
    assert not any(c[0] == "apply" for c in calls(state_path, "terraform")[-3:])
    # A plan for one environment is never applied to another.
    cli("deploy", "cloud-run", "plan", "--env", "poc", "--image", IMAGE, env_extra=overlay)
    other = cli("deploy", "cloud-run", "apply", "--env", "smoke", env_extra=overlay)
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
        "--env",
        "poc",
        "--image",
        "aisolutionslab/sobres:1.1.0",
        env_extra=overlay,
    )
    assert tag.exit_code == 2 and "not pinned by digest" in tag.stderr
    none = cli("deploy", "cloud-run", "plan", "--env", "poc", env_extra=overlay)
    assert none.exit_code == 2 and "needs --image" in none.stderr
    assert not state_path.exists()  # refused before any binary ran
    local = _workdir(env) / "module"
    local.mkdir(parents=True)
    (local / "terraform.tfstate").write_text("{}", encoding="utf-8")
    refused = cli(
        "deploy", "cloud-run", "plan", "--env", "poc", "--image", IMAGE, env_extra=overlay
    )
    assert refused.exit_code == 2 and "local Terraform state" in refused.stderr
    assert not any(c[0] in ("init", "plan") for c in calls(state_path, "terraform"))
    api_ctx = make_context(environ=overlay, surface="api")
    with pytest.raises(UsageError, match="terminal command"):
        plan(CloudRunPlanParams(env="poc", image=IMAGE), api_ctx)
    with pytest.raises(UsageError, match="terminal command"):
        apply(CloudRunApplyParams(env="poc"), api_ctx)


def test_preflight_failures_stop_before_terraform(
    cli: Callable[..., Any], env: dict[str, str], tmp_path: Path
) -> None:
    """Scenario: OH10 Plan then apply the saved plan (prerequisites)."""
    overlay, state_path = cloud_environment(
        env, tmp_path, state={"unauthenticated": True, "terraform_version": "1.5.7", "buckets": []}
    )
    result = cli("deploy", "cloud-run", "plan", "--env", "poc", "--image", IMAGE, env_extra=overlay)
    assert result.exit_code == 3
    assert "cloud:gcloud: gcloud has no active account" in result.stderr
    assert "gcloud auth login" in result.stderr
    assert "terraform 1.5.7 is outside the pinned range" in result.stderr
    assert f"state bucket gs://{PROJECT}-sobres-tfstate is missing" in result.stderr
    assert "bootstrap" in result.stderr and f"-var=project={PROJECT}" in result.stderr
    assert not any(c[0] in ("init", "plan", "apply") for c in calls(state_path, "terraform"))
    # Without the binaries at all, every line still carries its install step.
    bare = {**overlay, "PATH": env.get("PATH", "")}
    check = cli("deploy", "cloud-run", "check", "--format", "json", env_extra=bare)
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
    cli("deploy", "cloud-run", "plan", "--env", "poc", "--image", IMAGE, env_extra=overlay)
    cli("deploy", "cloud-run", "apply", "--env", "poc", env_extra=overlay)
    everything = set(DATA_RESOURCES + COMPUTE_RESOURCES)
    assert set(read_state(state_path)["resources"]) == everything
    # No confirmation (non-interactive) → nothing removed; wrong confirmation → nothing removed.
    silent = cli("deploy", "cloud-run", "destroy", "--env", "poc", env_extra=overlay)
    assert silent.exit_code == 2 and "confirmation does not match the project id" in silent.stderr
    wrong = cli(
        "deploy", "cloud-run", "destroy", "--env", "poc", "--confirm", "other", env_extra=overlay
    )
    assert wrong.exit_code == 2 and f"type {PROJECT} exactly" in wrong.stderr
    assert set(read_state(state_path)["resources"]) == everything
    # The project id typed back removes compute and leaves every data resource.
    gone = cli(
        "deploy", "cloud-run", "destroy", "--env", "poc", "--confirm", PROJECT, env_extra=overlay
    )
    assert gone.exit_code == 0, gone.stderr
    for address in COMPUTE_RESOURCES:
        assert f"  delete: {address}" in gone.stdout
    for address in DATA_RESOURCES:
        assert address not in gone.stdout
    assert "artifact bucket, backup bucket, Firestore database and state bucket stay" in gone.stdout
    assert set(read_state(state_path)["resources"]) == set(DATA_RESOURCES)
    again = cli(
        "deploy", "cloud-run", "destroy", "--env", "poc", "--confirm", PROJECT, env_extra=overlay
    )
    assert again.exit_code == 0 and "nothing to destroy in poc" in again.stdout
    # Data goes only with --include-data, a verified export and a second confirmation.
    no_export = cli(
        "deploy",
        "cloud-run",
        "destroy",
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
        "deploy", "cloud-run", "plan", "--env", "poc", "--image", IMAGE, env_extra=overlay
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
    planned = cli(
        "deploy", "cloud-run", "plan", "--env", "poc", "--image", IMAGE, env_extra=overlay
    )
    assert planned.exit_code == 0, planned.stderr
    applied = cli("deploy", "cloud-run", "apply", "--env", "poc", env_extra=overlay)
    assert applied.exit_code == 0, applied.stderr
    for argv in calls(state_path, "terraform"):
        joined = " ".join(argv)
        assert SENTINEL_KEY not in joined and "api_key" not in joined.lower()
    for path in (_workdir(env) / "plan.json", _workdir(env) / "outputs.json"):
        assert SENTINEL_KEY not in path.read_text(encoding="utf-8")
    check = cli("deploy", "cloud-run", "check", "--format", "json", env_extra=overlay)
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
    assert "delete_protection_state = var.protect_data" in main
    assert "force_destroy               = !var.protect_data" in main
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
        "deploy", "cloud-run", "check", "--env", "smoke", "--format", "json", env_extra=overlay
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
    strict = cli("deploy", "cloud-run", "check", "--strict", env_extra=overlay)
    assert strict.exit_code == 1
    table = cli("deploy", "cloud-run", "check", env_extra=overlay)
    assert "workload:service" in table.stdout and "billing" in table.stdout
