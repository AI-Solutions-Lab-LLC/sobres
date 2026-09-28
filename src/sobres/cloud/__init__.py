"""The hosted profile's deployment knowledge (0018 wave D4a).

What lives here, and nowhere else:

* which Secret Manager secret each secret-valued setting maps to, and whether
  the hosted profile needs it (``SECRETS``);
* the doctor checks ``sobres doctor --cloud`` and the ``deploy cloud-run``
  preflight run — ``gcloud`` authentication, the project, the region, the
  pinned Terraform range, the state bucket, IAM, every secret **by name**;
* the Terraform choreography: a working copy of the shipped module, remote
  state in the project's own bucket, a saved plan with its resource summary,
  and an apply that runs exactly that plan or refuses.

Values never pass through this module except on the way to ``gcloud secrets
versions add --data-file=-``; nothing here reads a secret back, prints one,
or hands one to Terraform. The project and region have no default: a cloud
command without ``gcp_project`` exits 3 naming the setting before any binary
is touched (OH16).
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sobres.cloud.tools import (
    TERRAFORM_INSTALL_HINT,
    CloudTools,
    parse_version,
    terraform_version_in_range,
)
from sobres.config import Config, read_config_file
from sobres.core.errors import ConfigurationError, SobresError, UsageError
from sobres.doctor import Check, CheckReport, CheckResult, declare_check
from sobres.settings import (
    ALPACA_KEY_ID,
    ALPACA_SECRET_KEY,
    AUTH_ALLOWLIST,
    CLOUD_ENV,
    DB_URL,
    FIREBASE_WEB_KEY,
    FRED_API_KEY,
    GCP_PROJECT,
    GCP_REGION,
    MASSIVE_API_KEY,
    SECRETS_BACKEND,
    SESSION_SIGNING_KEY,
    Setting,
    all_settings,
)

MODULE_DIR = Path(__file__).parent / "terraform"
"""The Terraform root module ships inside the package so an installed CLI can deploy."""
BOOTSTRAP_DIR = MODULE_DIR / "bootstrap"
ENVIRONMENTS: tuple[str, ...] = ("smoke", "poc")
STATE_PREFIX = "envs"
DEPLOYER_ROLES: tuple[str, ...] = ("roles/owner", "roles/editor")
DATA_RESOURCE_TYPES: tuple[str, ...] = ("google_storage_bucket", "google_firestore_database")
"""Resources `deploy cloud-run destroy` never removes without --include-data."""
PROJECT_FIX = f"run: sobres config set {GCP_PROJECT.key} <project-id>"
REGION_FIX = f"run: sobres config set {GCP_REGION.key} us-central1"

WORKLOAD_LIMITS = {
    "service": "1 vCPU, 1 GiB, request-billed, min 0 / max 1 instance, concurrency 8, 60 s timeout",
    "jobs": "1 task, parallelism 1, 30 min timeout, 1 platform retry",
    "schedules": "daily research scan and hourly weekday deadline check",
}
COST_ASSUMPTIONS = (
    "hosting reserve $0-5/month; billing alerts are not spend caps; market data is budgeted "
    "separately and may dominate; account-wide free tier may already be consumed"
)


# --------------------------------------------------------------------------- #
# Settings-derived facts
# --------------------------------------------------------------------------- #


PROJECT_ID = re.compile(r"^[a-z][a-z0-9-]{4,28}[a-z0-9]$")
"""Google's project-id shape: 6-30 chars, lowercase letters, digits and hyphens, letter first."""


def validate_project_id(value: str) -> str:
    project = value.strip()
    if not PROJECT_ID.match(project):
        raise UsageError(
            f"{project!r} is not a Google Cloud project id",
            hint="use the project *id* (lowercase, 6-30 characters), not its name or number",
        )
    return project


def require_project(config: Config) -> str:
    """OH16: the project is configuration with no default; missing → exit 3 with the fix."""
    value = config.get(GCP_PROJECT.key)
    if not value:
        raise ConfigurationError(
            f"{GCP_PROJECT.key} is not set ({GCP_PROJECT.env}); cloud commands need a project",
            hint=PROJECT_FIX,
        )
    return validate_project_id(str(value))


def resolve_project(config: Config, given: str | None, *, deploying: bool = False) -> str:
    """The project a cloud command acts on.

    A deployment takes it as an explicit ``--project`` argument, every time: no
    setting, environment variable or file stands in for it, so nothing can deploy
    into a project nobody typed. The other cloud commands accept ``--project`` as an
    override of the ``gcp_project`` setting. Either way a value that disagrees with
    a configured one is refused rather than silently preferred.
    """
    if given is None:
        if deploying:
            raise ConfigurationError(
                f"{GCP_PROJECT.key} was not given: a deployment names its project explicitly "
                f"with --project, and {GCP_PROJECT.env} is not consulted for that",
                hint="add: --project <project-id>  (the id, never a default)",
            )
        return require_project(config)
    project = validate_project_id(given)
    configured = config.get(GCP_PROJECT.key)
    if configured and str(configured) != project:
        raise UsageError(
            f"--project {project} disagrees with the configured {GCP_PROJECT.key} "
            f"{configured} (from {config.source(GCP_PROJECT.key)})",
            hint=f"pass the configured project, or change it: sobres config set "
            f"{GCP_PROJECT.key} {project}",
        )
    return project


def require_region(config: Config) -> str:
    value = config.get(GCP_REGION.key)
    if not value:
        raise ConfigurationError(
            f"{GCP_REGION.key} is not set ({GCP_REGION.env}); cloud commands need a region",
            hint=REGION_FIX,
        )
    return str(value)


def environment_for(config: Config, requested: str | None) -> str:
    name = requested or str(config.get(CLOUD_ENV.key) or "")
    if name not in ENVIRONMENTS:
        raise UsageError(
            f"unknown environment {name!r}",
            hint=f"use --env with one of: {', '.join(ENVIRONMENTS)}",
        )
    return name


def is_gcp_mode(config: Config) -> bool:
    return str(config.get(SECRETS_BACKEND.key) or "file") == "gcp"


def state_bucket_name(project: str) -> str:
    """One state bucket per project; environments are prefixes inside it."""
    return f"{project}-sobres-tfstate"


def local_secret_keys(config: Config) -> list[str]:
    """Secret-valued keys present in the config *file* (not env), for the gcp-mode rule."""
    try:
        values = read_config_file(config.path)
    except ConfigurationError:
        return []
    secret_keys = {s.key for s in all_settings() if s.secret and s.key != DB_URL.key}
    return sorted(k for k in values if k in secret_keys)


# --------------------------------------------------------------------------- #
# Secrets by name
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class CloudSecret:
    setting: Setting
    name: str
    """The Secret Manager secret id in the configured project."""
    required: bool
    consumer: str
    """Which runtime identity reads it (recorded, never the value)."""
    identities: tuple[str, ...] = ("web", "jobs")
    """The service-account roles Terraform binds as accessors; the check verifies exactly these."""


SECRETS: tuple[CloudSecret, ...] = (
    CloudSecret(FRED_API_KEY, "sobres-api-key-fred-key", True, "web service and research jobs"),
    CloudSecret(ALPACA_KEY_ID, "sobres-api-key-alpaca-key", False, "paper-broker profile only"),
    CloudSecret(
        ALPACA_SECRET_KEY, "sobres-api-key-alpaca-secret", False, "paper-broker profile only"
    ),
    # Stored now so `init` and `secrets set` accept it in cloud mode; no runtime reads it
    # until the 0018 options adapter lands, so Terraform binds it to no identity yet.
    CloudSecret(
        MASSIVE_API_KEY,
        "sobres-api-key-massive-key",
        False,
        "options research (0018); not bound to the runtime yet",
        identities=(),
    ),
    CloudSecret(
        SESSION_SIGNING_KEY,
        "sobres-session-signing-key",
        True,
        "web service (signs the browser session after a managed sign-in; ADR 0001)",
        identities=("web",),
    ),
)


def secret_for(setting_key: str) -> CloudSecret:
    for secret in SECRETS:
        if secret.setting.key == setting_key:
            return secret
    known = ", ".join(s.setting.key for s in SECRETS)
    raise UsageError(
        f"{setting_key!r} is not a cloud secret",
        hint=f"secrets the hosted profile knows: {known}",
    )


def manual_secret_commands(project: str, secret: CloudSecret) -> str:
    """The exact ``gcloud`` commands the fix line names (OH12)."""
    return (
        f"gcloud secrets create {secret.name} --project={project} "
        f"--replication-policy=automatic && gcloud secrets versions add {secret.name} "
        f"--project={project} --data-file=-"
    )


def secret_fix(project: str, secret: CloudSecret) -> str:
    return (
        f"run: sobres secrets set {secret.setting.key}  "
        f"(by hand: {manual_secret_commands(project, secret)})"
    )


@dataclass(frozen=True)
class SecretStatus:
    present: bool
    latest_version: int | None = None


def _version_number(name: str) -> int | None:
    tail = name.rstrip("/").rsplit("/", 1)[-1]
    return int(tail) if tail.isdigit() else None


def secret_status(tools: CloudTools, project: str, secret: CloudSecret) -> SecretStatus:
    """Present with its newest enabled version number, or missing. Never a value."""
    result = tools.gcloud(
        "secrets",
        "versions",
        "list",
        secret.name,
        f"--project={project}",
        "--filter=state:enabled",
        "--format=json",
    )
    if not result.ok:
        return SecretStatus(False)
    try:
        versions = json.loads(result.stdout or "[]")
    except ValueError:
        return SecretStatus(False)
    numbers = [n for n in (_version_number(str(v.get("name", ""))) for v in versions) if n]
    if not numbers:
        return SecretStatus(False)
    return SecretStatus(True, max(numbers))


def add_secret_version(tools: CloudTools, project: str, secret: CloudSecret, value: str) -> int:
    """Create the container if it does not exist, then add ``value`` as a version (OH15).

    The value goes to ``gcloud`` on stdin and is not retained here. Returns the new
    version number.
    """
    exists = tools.gcloud(
        "secrets", "describe", secret.name, f"--project={project}", "--format=value(name)"
    )
    if not exists.ok:
        created = tools.gcloud(
            "secrets",
            "create",
            secret.name,
            f"--project={project}",
            "--replication-policy=automatic",
            "--labels=app=sobres",
        )
        if not created.ok:
            raise ConfigurationError(
                f"could not create secret {secret.name} in {project}: "
                f"{_first_line(created.stderr)}",
                hint="check the project id and that you have roles/secretmanager.admin",
            )
    added = tools.gcloud(
        "secrets",
        "versions",
        "add",
        secret.name,
        f"--project={project}",
        "--data-file=-",
        "--format=value(name)",
        stdin=value,
    )
    if not added.ok:
        raise ConfigurationError(
            f"could not add a version to {secret.name}: {_first_line(added.stderr)}",
            hint="check that you have roles/secretmanager.secretVersionAdder on the secret",
        )
    number = _version_number(added.stdout.strip())
    if number is None:
        status = secret_status(tools, project, secret)
        number = status.latest_version or 0
    return number


def _first_line(text: str) -> str:
    return text.strip().splitlines()[0] if text.strip() else "(no output)"


# --------------------------------------------------------------------------- #
# Doctor checks (cloud=True: only under --cloud and the deployment preflight)
# --------------------------------------------------------------------------- #


def tools_for(ctx: Any) -> CloudTools:
    """The binaries, or an in-process double a test registered as ``sources["cloud"]``."""
    double = ctx.sources.get("cloud") if hasattr(ctx, "sources") else None
    if double is not None:
        return double  # type: ignore[no-any-return]
    return CloudTools(ctx.environ)


def gcloud_account(tools: CloudTools) -> str | None:
    result = tools.gcloud("auth", "list", "--filter=status:ACTIVE", "--format=value(account)")
    if not result.ok:
        return None
    first = result.stdout.strip().splitlines()
    return first[0].strip() if first and first[0].strip() else None


def _member_for(account: str) -> str:
    kind = "serviceAccount" if account.endswith("gserviceaccount.com") else "user"
    return f"{kind}:{account}"


def _gcloud_auth(ctx: Any) -> CheckResult:
    account = gcloud_account(tools_for(ctx))
    if account is None:
        return CheckResult(
            "fail",
            "gcloud has no active account",
            "run: gcloud auth login && gcloud auth application-default login",
        )
    return CheckResult("ok", f"authenticated as {account}", detail={"account": account})


declare_check(Check("cloud:gcloud", "cloud", _gcloud_auth, cloud=True))


def _project(ctx: Any) -> CheckResult:
    value = ctx.config.get(GCP_PROJECT.key)
    if not value:
        return CheckResult("fail", f"{GCP_PROJECT.key} is not set", PROJECT_FIX)
    project = str(value)
    result = tools_for(ctx).gcloud("projects", "describe", project, "--format=value(projectId)")
    if not result.ok:
        return CheckResult(
            "fail",
            f"project {project} is not accessible: {_first_line(result.stderr)}",
            "check the project id and your access: gcloud projects list",
        )
    return CheckResult("ok", f"project {project}", detail={"project": project})


declare_check(Check("cloud:project", "cloud", _project, cloud=True))


def _region(ctx: Any) -> CheckResult:
    value = ctx.config.get(GCP_REGION.key)
    if not value:
        return CheckResult("fail", f"{GCP_REGION.key} is not set", REGION_FIX)
    return CheckResult("ok", f"region {value}", detail={"region": str(value)})


declare_check(Check("cloud:region", "cloud", _region, cloud=True))


def terraform_version(tools: CloudTools) -> tuple[int, ...] | None:
    result = tools.terraform("version", "-json", cwd=Path.cwd())
    if not result.ok:
        return None
    try:
        text = str(json.loads(result.stdout)["terraform_version"])
    except (ValueError, KeyError, TypeError):
        return None
    return parse_version(text)


def _terraform(ctx: Any) -> CheckResult:
    version = terraform_version(tools_for(ctx))
    if version is None:
        return CheckResult("fail", "terraform did not report a version", TERRAFORM_INSTALL_HINT)
    text = ".".join(str(v) for v in version)
    if not terraform_version_in_range(version):
        return CheckResult(
            "fail", f"terraform {text} is outside the pinned range", TERRAFORM_INSTALL_HINT
        )
    return CheckResult("ok", f"terraform {text}", detail={"version": text})


declare_check(Check("cloud:terraform", "cloud", _terraform, cloud=True))


def bootstrap_hint(project: str, region: str) -> str:
    return (
        f"create it once with the bootstrap module: terraform -chdir={BOOTSTRAP_DIR} init && "
        f"terraform -chdir={BOOTSTRAP_DIR} apply -var=project={project} -var=region={region}"
    )


def _state_bucket(ctx: Any) -> CheckResult:
    project = ctx.config.get(GCP_PROJECT.key)
    if not project:
        return CheckResult("skip", f"{GCP_PROJECT.key} not set; state bucket unknown")
    bucket = state_bucket_name(str(project))
    result = tools_for(ctx).gcloud(
        "storage", "buckets", "describe", f"gs://{bucket}", "--format=value(name)"
    )
    if not result.ok:
        region = str(ctx.config.get(GCP_REGION.key) or "<region>")
        return CheckResult(
            "fail", f"state bucket gs://{bucket} is missing", bootstrap_hint(str(project), region)
        )
    return CheckResult("ok", f"state bucket gs://{bucket}", detail={"bucket": bucket})


declare_check(Check("cloud:state-bucket", "cloud", _state_bucket, cloud=True))


def _iam(ctx: Any) -> CheckResult:
    project = ctx.config.get(GCP_PROJECT.key)
    if not project:
        return CheckResult("skip", f"{GCP_PROJECT.key} not set; IAM not checked")
    tools = tools_for(ctx)
    account = gcloud_account(tools)
    if account is None:
        return CheckResult("skip", "no active gcloud account; IAM not checked")
    result = tools.gcloud("projects", "get-iam-policy", str(project), "--format=json")
    if not result.ok:
        return CheckResult(
            "fail",
            f"could not read the IAM policy of {project}: {_first_line(result.stderr)}",
            "ask a project owner for roles/viewer at least, then retry",
        )
    try:
        bindings = json.loads(result.stdout or "{}").get("bindings", [])
    except ValueError:
        bindings = []
    member = _member_for(account)
    roles = sorted(str(b.get("role")) for b in bindings if member in b.get("members", []))
    grant = (
        f"grant a deployer role: gcloud projects add-iam-policy-binding {project} "
        f"--member={member} --role=roles/editor"
    )
    if not roles:
        return CheckResult("fail", f"{account} has no role in {project}", grant)
    if not any(r in DEPLOYER_ROLES for r in roles):
        return CheckResult(
            "warn", f"{account} holds {', '.join(roles)}; Terraform may lack permissions", grant
        )
    return CheckResult("ok", f"{account}: {', '.join(roles)}", detail={"roles": roles})


declare_check(Check("cloud:iam", "cloud", _iam, cloud=True))


def _secret_check(secret: CloudSecret) -> Any:
    def run(ctx: Any) -> CheckResult:
        project = ctx.config.get(GCP_PROJECT.key)
        if not project:
            return CheckResult("skip", f"{GCP_PROJECT.key} not set; {secret.name} not checked")
        status = secret_status(tools_for(ctx), str(project), secret)
        if status.present:
            return CheckResult(
                "ok",
                f"{secret.name} present (version {status.latest_version})",
                detail={"name": secret.name, "version": status.latest_version},
            )
        return CheckResult(
            "fail" if secret.required else "warn",
            f"{secret.name} missing" + ("" if secret.required else " (optional)"),
            secret_fix(str(project), secret),
            detail={"name": secret.name, "required": secret.required},
        )

    return run


for _secret in SECRETS:
    declare_check(
        Check(f"cloud:secret:{_secret.setting.key}", "cloud", _secret_check(_secret), cloud=True)
    )

ALLOWLIST_FIX = (
    f"run: sobres config set {AUTH_ALLOWLIST.key} you@example.com:owner,them@example.com"
)
API_KEY_FIX = (
    f"run: sobres config set {FIREBASE_WEB_KEY.key} <browser key>  ({FIREBASE_WEB_KEY.obtain})"
)


def sign_in_configuration(config: Config) -> tuple[str, str]:
    """The allowlist and the browser key the hosted profile signs people in with (D3).

    Both are plain configuration, passed to Terraform as variables; neither is a secret.
    Missing, the compute tier must not be planned: a site nobody can sign into is not a
    deployment, so this exits 3 with the fix rather than applying something unusable.
    """
    from sobres.api.identity import Allowlist

    allowlist = str(config.get(AUTH_ALLOWLIST.key) or "").strip()
    if not len(Allowlist.parse(allowlist)):
        raise ConfigurationError(
            f"{AUTH_ALLOWLIST.key} names nobody; the hosted site could not sign anyone in",
            hint=ALLOWLIST_FIX,
        )
    api_key = str(config.get(FIREBASE_WEB_KEY.key) or "").strip()
    if not api_key:
        raise ConfigurationError(
            f"{FIREBASE_WEB_KEY.key} is not set; the sign-in page could not load the SDK",
            hint=API_KEY_FIX,
        )
    return allowlist, api_key


def _sign_in(ctx: Any) -> CheckResult:
    """Managed sign-in is configuration: the allowlist, the browser key, and the console
    steps Terraform cannot take (enable the providers; authorize the service's host)."""
    from sobres.api.identity import Allowlist

    try:
        allowlist_text, _ = sign_in_configuration(ctx.config)
    except ConfigurationError as exc:
        return CheckResult("fail", f"sign-in: {exc}", exc.hint)
    allowlist = Allowlist.parse(allowlist_text)
    project = ctx.config.get(GCP_PROJECT.key) or "<project>"
    return CheckResult(
        "ok",
        f"sign-in: firebase, {len(allowlist)} allowlisted ({allowlist.owners} owner); "
        f"enable Google and email-link sign-in for {project} in the Firebase console and "
        "authorize the service host after the first apply (outputs: sign_in)",
        detail={
            "backend": "firebase",
            "allowlisted": len(allowlist),
            "owners": allowlist.owners,
            "console": f"https://console.firebase.google.com/project/{project}/authentication",
        },
    )


declare_check(Check("cloud:sign-in", "cloud", _sign_in, cloud=True))

COMPUTE_CHECKS: tuple[str, ...] = ("cloud:sign-in",)
"""Prerequisites of the compute tier only: a destroy neither needs nor asks for them."""

CLOUD_CHECKS: tuple[str, ...] = (
    "cloud:gcloud",
    "cloud:project",
    "cloud:region",
    "cloud:terraform",
    "cloud:state-bucket",
    "cloud:iam",
    *(f"cloud:secret:{s.setting.key}" for s in SECRETS),
    *COMPUTE_CHECKS,
)


def _local_secrets(ctx: Any) -> CheckResult:
    """In gcp mode the config file holds no secret (OH14); in file mode it is the store."""
    if not is_gcp_mode(ctx.config):
        return CheckResult("ok", "secrets backend: file (API keys live in the 0600 config file)")
    found = local_secret_keys(ctx.config)
    if found:
        unsets = "; ".join(f"sobres config unset {k}" for k in found)
        sets = "; ".join(f"sobres secrets set {k}" for k in found)
        return CheckResult(
            "fail",
            f"config file {ctx.config.path} holds secret(s) {', '.join(found)} "
            f"while {SECRETS_BACKEND.key} is gcp",
            f"run: {unsets}  then re-enter each with: {sets}",
            detail={"keys": found},
        )
    return CheckResult("ok", "secrets backend: gcp; the config file holds no secret")


declare_check(Check("local-secrets", "configuration", _local_secrets))


# --------------------------------------------------------------------------- #
# Terraform through the CLI
# --------------------------------------------------------------------------- #

DIGEST_MARKER = "@sha256:"


def validate_image(image: str) -> str:
    """The hosted profile deploys an immutable digest, never a floating tag."""
    ref = image.strip()
    marker = ref.find(DIGEST_MARKER)
    digest = ref[marker + len(DIGEST_MARKER) :] if marker > 0 else ""
    if len(digest) != 64 or any(ch not in "0123456789abcdef" for ch in digest):
        raise UsageError(
            f"image {ref!r} is not pinned by digest",
            hint=(
                "use <repository>@sha256:<64 hex>; find it with: "
                "docker buildx imagetools inspect aisolutionslab/sobres:<version>"
            ),
        )
    return ref


@dataclass
class PlanRecord:
    """What ``plan`` saved: enough for ``apply`` to run exactly that plan or refuse."""

    environment: str
    project: str
    region: str
    mode: str
    """deploy | remove-compute | unprotect-data | destroy"""
    created_at: str
    state_serial: int
    plan_file: str
    variables: dict[str, Any]
    changes: dict[str, list[str]] = field(default_factory=dict)
    applied_at: str | None = None
    export_sha256: str | None = None

    @property
    def total_changes(self) -> int:
        return sum(len(v) for v in self.changes.values())

    def summary(self) -> str:
        counts = ", ".join(f"{len(v)} to {k}" for k, v in sorted(self.changes.items()) if v)
        return counts or "no changes"

    def to_json(self) -> str:
        return json.dumps(asdict(self), indent=2, sort_keys=True) + "\n"

    @classmethod
    def from_json(cls, text: str) -> PlanRecord:
        data = json.loads(text)
        return cls(**data)


class Deployment:
    """One environment's Terraform working directory and remote state."""

    def __init__(
        self,
        config: Config,
        tools: CloudTools,
        *,
        project: str | None = None,
        environment: str | None = None,
        workdir: Path | None = None,
    ) -> None:
        # Settings first, binaries never: a missing project exits 3 before any call (OH16).
        # A deployment's project is the explicit argument it was given, never a default.
        self.project = resolve_project(config, project, deploying=True)
        self.region = require_region(config)
        self.environment = environment_for(config, environment)
        self.config = config
        self.tools = tools
        # Beside the config file: the per-install directory the operator already controls
        # (SOBRES_CONFIG_FILE), on the volume in the container, isolated in tests.
        self.workdir = workdir or config.path.parent / "terraform" / self.environment
        self.module = self.workdir / "module"

    # ---------------------------------------------------------------- layout
    @property
    def state_bucket(self) -> str:
        return state_bucket_name(self.project)

    @property
    def state_prefix(self) -> str:
        return f"{STATE_PREFIX}/{self.environment}"

    @property
    def record_path(self) -> Path:
        return self.workdir / "plan.json"

    @property
    def plan_path(self) -> Path:
        return self.workdir / "plan.tfplan"

    @property
    def outputs_path(self) -> Path:
        return self.workdir / "outputs.json"

    def prepare_module(self) -> Path:
        """Refresh the working copy of the shipped module; refuse local state (OH10)."""
        self.workdir.mkdir(parents=True, exist_ok=True)
        shutil.copytree(
            MODULE_DIR,
            self.module,
            dirs_exist_ok=True,
            ignore=shutil.ignore_patterns("bootstrap", "__pycache__", "*.pyc"),
        )
        local_state = self.module / "terraform.tfstate"
        if local_state.exists():
            raise UsageError(
                f"{local_state} is local Terraform state; the CLI only runs against the "
                f"remote state in gs://{self.state_bucket}",
                hint="move that file away (it was not written by sobres) and re-run plan",
            )
        return self.module

    # ------------------------------------------------------------- terraform
    def init(self) -> None:
        result = self.tools.terraform(
            "init",
            "-input=false",
            "-reconfigure",
            f"-backend-config=bucket={self.state_bucket}",
            f"-backend-config=prefix={self.state_prefix}",
            cwd=self.module,
        )
        if not result.ok:
            raise ConfigurationError(
                f"terraform init failed: {_first_line(result.stderr)}",
                hint="run: sobres doctor --cloud  (the state bucket and gcloud login must pass)",
            )

    def state_serial(self) -> int:
        result = self.tools.terraform("state", "pull", cwd=self.module)
        if not result.ok:
            raise SobresError(
                f"terraform state pull failed: {_first_line(result.stderr)}",
                hint="run: sobres deploy cloud-run check",
            )
        text = result.stdout.strip()
        if not text:
            return 0
        try:
            return int(json.loads(text).get("serial", 0))
        except (ValueError, TypeError):
            return 0

    def _variables(
        self, *, image: str | None, deploy_compute: bool, protect_data: bool
    ) -> dict[str, Any]:
        # The compute tier signs people in through the allowlist and the browser key;
        # both are configuration the operator set (exit 3 with the fix when absent).
        allowlist, api_key = sign_in_configuration(self.config) if deploy_compute else ("", "")
        return {
            "project": self.project,
            "region": self.region,
            "environment": self.environment,
            "image": image or "",
            "deploy_compute": deploy_compute,
            "protect_data": protect_data,
            "auth_allowlist": allowlist,
            "firebase_web_key": api_key,
        }

    def plan(
        self,
        *,
        mode: str,
        image: str | None = None,
        deploy_compute: bool = True,
        protect_data: bool = True,
        destroy: bool = False,
    ) -> PlanRecord:
        """``terraform plan -out`` with a resource summary from ``terraform show -json``."""
        variables = self._variables(
            image=image, deploy_compute=deploy_compute, protect_data=protect_data
        )
        serial = self.state_serial()
        changes = self._terraform_plan(variables, out=self.plan_path, destroy=destroy)
        record = PlanRecord(
            environment=self.environment,
            project=self.project,
            region=self.region,
            mode=mode,
            created_at=datetime.now(UTC).isoformat(timespec="seconds"),
            state_serial=serial,
            plan_file=str(self.plan_path),
            variables=variables,
            changes=changes,
        )
        self.record_path.write_text(record.to_json(), encoding="utf-8")
        return record

    def _terraform_plan(
        self, variables: dict[str, Any], *, out: Path, destroy: bool
    ) -> dict[str, list[str]]:
        """``terraform plan -detailed-exitcode -out``; the changes it would make, by action."""
        args = ["plan", "-input=false", "-detailed-exitcode", f"-out={out}"]
        if destroy:
            args.append("-destroy")
        for key, value in variables.items():
            rendered = str(value).lower() if isinstance(value, bool) else str(value)
            args.append(f"-var={key}={rendered}")
        result = self.tools.terraform(*args, cwd=self.module)
        if result.returncode not in (0, 2):
            raise SobresError(
                f"terraform plan failed: {_first_line(result.stderr)}",
                hint="fix the reported problem, then run plan again",
            )
        return self.plan_changes(out) if result.returncode == 2 else {}

    def drift(self) -> dict[str, list[str]] | None:
        """What a plan with the last applied variables would change now: drift since apply.

        Reads the working copy and remote state only; the saved plan and its record are
        untouched. None when nothing was ever applied here.
        """
        record = self.load_record()
        if record is None or record.applied_at is None:
            return None
        self.prepare_module()
        self.init()
        return self._terraform_plan(
            dict(record.variables), out=self.workdir / "drift.tfplan", destroy=False
        )

    def plan_changes(self, plan_path: Path | None = None) -> dict[str, list[str]]:
        target = plan_path or self.plan_path
        result = self.tools.terraform("show", "-json", str(target), cwd=self.module)
        if not result.ok:
            raise SobresError(
                f"terraform show failed: {_first_line(result.stderr)}",
                hint="run plan again",
            )
        try:
            document = json.loads(result.stdout or "{}")
        except ValueError as exc:
            raise SobresError("terraform show returned no JSON", hint="run plan again") from exc
        changes: dict[str, list[str]] = {}
        for change in document.get("resource_changes", []):
            actions = [str(a) for a in change.get("change", {}).get("actions", [])]
            if not actions or actions == ["no-op"] or actions == ["read"]:
                continue
            action = "replace" if len(actions) > 1 else actions[0]
            changes.setdefault(action, []).append(str(change.get("address", "?")))
        return {k: sorted(v) for k, v in changes.items()}

    def load_record(self) -> PlanRecord | None:
        if not self.record_path.exists():
            return None
        return PlanRecord.from_json(self.record_path.read_text(encoding="utf-8"))

    def save_record(self, record: PlanRecord) -> None:
        self.record_path.write_text(record.to_json(), encoding="utf-8")

    def apply(self, record: PlanRecord) -> dict[str, Any]:
        """Apply exactly the saved plan; refuse anything stale (OH10)."""
        again = f"run: sobres deploy cloud-run plan --env {self.environment}  and review it"
        if record.applied_at is not None:
            raise UsageError(
                f"the saved plan for {self.environment} was already applied at {record.applied_at}",
                hint=again,
            )
        if record.environment != self.environment or record.project != self.project:
            raise UsageError(
                f"the saved plan is for {record.project}/{record.environment}, "
                f"not {self.project}/{self.environment}",
                hint=again,
            )
        if not Path(record.plan_file).exists():
            raise UsageError(f"the plan file {record.plan_file} is gone", hint=again)
        serial = self.state_serial()
        if serial != record.state_serial:
            raise UsageError(
                f"the saved plan is stale: state serial was {record.state_serial} at plan time, "
                f"it is {serial} now",
                hint=again,
            )
        if record.total_changes:
            result = self.tools.terraform(
                "apply", "-input=false", record.plan_file, cwd=self.module
            )
            if not result.ok:
                raise SobresError(
                    f"terraform apply failed: {_first_line(result.stderr)}",
                    hint="the state is consistent; fix the problem and plan again",
                )
        record.applied_at = datetime.now(UTC).isoformat(timespec="seconds")
        self.save_record(record)
        outputs = self.outputs()
        self.outputs_path.write_text(
            json.dumps(outputs, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
        return outputs

    def outputs(self) -> dict[str, Any]:
        """Terraform outputs feed the CLI; nothing is retyped by hand."""
        result = self.tools.terraform("output", "-json", cwd=self.module)
        if not result.ok:
            return {}
        try:
            raw = json.loads(result.stdout or "{}")
        except ValueError:
            return {}
        return {k: v.get("value") for k, v in raw.items() if isinstance(v, dict)}

    def load_outputs(self) -> dict[str, Any]:
        if not self.outputs_path.exists():
            return {}
        data = json.loads(self.outputs_path.read_text(encoding="utf-8"))
        return dict(data) if isinstance(data, dict) else {}


def data_resources_in(changes: dict[str, list[str]]) -> list[str]:
    """Addresses of protected data resources a plan would delete."""
    doomed = changes.get("delete", []) + changes.get("replace", [])
    return sorted(a for a in doomed if a.split(".")[0] in DATA_RESOURCE_TYPES)


def verified_export(path: Path) -> str:
    """OH11: removing data needs a recorded verified export; return its sha256."""
    if not path.exists() or not path.is_file():
        raise UsageError(f"export {path} does not exist", hint="run: sobres db export --to <path>")
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    if path.stat().st_size == 0:
        raise UsageError(f"export {path} is empty", hint="run: sobres db export --to <path>")
    return digest.hexdigest()


# --------------------------------------------------------------------------- #
# After a deploy: what the last apply recorded, checked against what is running
# --------------------------------------------------------------------------- #

HEALTH_PATH = "/api/v1/health"
HEALTH_TIMEOUT_S = 5.0
ACCESSOR_ROLE = "roles/secretmanager.secretAccessor"


def deployment_from_config(ctx: Any) -> Deployment | None:
    """The environment the settings name, or None when no project is configured."""
    project = ctx.config.get(GCP_PROJECT.key)
    if not project or not ctx.config.get(GCP_REGION.key):
        return None
    return Deployment(ctx.config, tools_for(ctx), project=str(project))


@dataclass(frozen=True)
class Deployed:
    """The recorded outputs of the last apply, or why there are none to check."""

    deployment: Deployment | None
    outputs: dict[str, Any]
    skip: str | None

    @property
    def compute(self) -> bool:
        return bool(self.outputs.get("service_url"))


def deployed_for(ctx: Any) -> Deployed:
    deployment = deployment_from_config(ctx)
    if deployment is None:
        return Deployed(
            None, {}, f"{GCP_PROJECT.key} or {GCP_REGION.key} not set; nothing deployed"
        )
    outputs = deployment.load_outputs()
    if not outputs:
        return Deployed(
            deployment,
            {},
            f"no apply recorded for {deployment.environment} beside {deployment.workdir.parent}; "
            f"run: sobres deploy cloud-run plan --project {deployment.project} "
            f"--env {deployment.environment}  then apply",
        )
    if not outputs.get("service_url"):
        return Deployed(
            deployment,
            outputs,
            f"compute is not deployed in {deployment.environment} (service_url is null)",
        )
    return Deployed(deployment, outputs, None)


def _run_service(tools: CloudTools, project: str, region: str, name: str) -> dict[str, Any] | None:
    result = tools.gcloud(
        "run",
        "services",
        "describe",
        name,
        f"--project={project}",
        f"--region={region}",
        "--format=json",
    )
    if not result.ok:
        return None
    try:
        return dict(json.loads(result.stdout or "{}"))
    except ValueError:
        return None


def _ready(resource: dict[str, Any]) -> bool:
    for condition in resource.get("status", {}).get("conditions", []):
        if condition.get("type") == "Ready":
            return str(condition.get("status")) == "True"
    return False


def _deployed_service(ctx: Any) -> CheckResult:
    deployed = deployed_for(ctx)
    if deployed.skip or deployed.deployment is None:
        return CheckResult("skip", deployed.skip or "nothing deployed")
    dep = deployed.deployment
    name = str(deployed.outputs.get("service_name") or "")
    reapply = (
        f"run: sobres deploy cloud-run plan --project {dep.project} --env {dep.environment} "
        f"--image <digest>  then apply"
    )
    service = _run_service(dep.tools, dep.project, dep.region, name)
    if service is None:
        return CheckResult("fail", f"service {name} is not in {dep.project}/{dep.region}", reapply)
    containers = service.get("spec", {}).get("template", {}).get("spec", {}).get("containers", [])
    running = str(containers[0].get("image", "")) if containers else ""
    recorded = str(deployed.outputs.get("image") or "")
    if recorded and running != recorded:
        return CheckResult(
            "fail",
            f"service {name} runs {running or '(unknown image)'}, the last apply recorded "
            f"{recorded}",
            reapply,
            detail={"running": running, "recorded": recorded},
        )
    if not _ready(service):
        return CheckResult(
            "fail",
            f"service {name} is not Ready",
            f"inspect: gcloud run services describe {name} --project={dep.project} "
            f"--region={dep.region}",
        )
    revision = service.get("status", {}).get("latestReadyRevisionName", "?")
    return CheckResult(
        "ok",
        f"service {name} Ready on {revision} with the recorded image",
        detail={"service": name, "revision": revision, "image": running},
    )


declare_check(Check("deployed:service", "deployed", _deployed_service, cloud=True))


def probe_health(url: str) -> tuple[bool, str]:
    """GET the health endpoint; (ready, message). Never raises."""
    import httpx

    try:
        response = httpx.get(url, timeout=HEALTH_TIMEOUT_S, follow_redirects=True)
    except httpx.HTTPError as exc:
        return False, f"unreachable ({type(exc).__name__})"
    if response.status_code != 200:
        return False, f"HTTP {response.status_code}"
    try:
        body = response.json()
    except ValueError:
        return False, "HTTP 200 but no JSON body"
    if body.get("app") != "sobres":
        return False, "HTTP 200 but not a sobres health document"
    if not body.get("ready"):
        failing = [k for k, v in dict(body.get("checks", {})).items() if v == "fail"]
        return False, "not ready: " + (", ".join(failing) or "health check failed")
    return True, f"ready, sobres {body.get('version')}"


def _deployed_health(ctx: Any) -> CheckResult:
    deployed = deployed_for(ctx)
    if deployed.skip or deployed.deployment is None:
        return CheckResult("skip", deployed.skip or "nothing deployed")
    url = str(deployed.outputs["service_url"]).rstrip("/") + HEALTH_PATH
    ok, message = probe_health(url)
    if not ok:
        return CheckResult(
            "fail",
            f"{url}: {message}",
            f"read the service logs: gcloud run services logs read "
            f"{deployed.outputs.get('service_name')} --project={deployed.deployment.project} "
            f"--region={deployed.deployment.region} --limit=50",
        )
    return CheckResult("ok", f"{url}: {message}", detail={"url": url})


declare_check(Check("deployed:health", "deployed", _deployed_health, network=True, cloud=True))


def _secret_policy_members(tools: CloudTools, project: str, name: str) -> set[str] | None:
    result = tools.gcloud(
        "secrets", "get-iam-policy", name, f"--project={project}", "--format=json"
    )
    if not result.ok:
        return None
    try:
        bindings = json.loads(result.stdout or "{}").get("bindings", [])
    except ValueError:
        return None
    return {
        str(m) for b in bindings if b.get("role") == ACCESSOR_ROLE for m in b.get("members", [])
    }


def _deployed_secret_access(ctx: Any) -> CheckResult:
    """OH13: the consuming identities, not the operator, can read each bound secret."""
    deployed = deployed_for(ctx)
    if deployed.skip or deployed.deployment is None:
        return CheckResult("skip", deployed.skip or "nothing deployed")
    dep = deployed.deployment
    accounts = {k: str(v) for k, v in dict(deployed.outputs.get("service_accounts") or {}).items()}
    consumers = [f"serviceAccount:{accounts[k]}" for k in ("web", "jobs") if accounts.get(k)]
    if not consumers:
        return CheckResult("skip", "no runtime service accounts recorded")
    missing: list[str] = []
    checked = 0
    for secret in SECRETS:
        members = _secret_policy_members(dep.tools, dep.project, secret.name)
        if members is None:
            if secret.required:
                missing.append(f"{secret.name} (policy unreadable)")
            continue
        checked += 1
        # Exactly the identities Terraform binds for this secret: the jobs never hold the
        # session signing key, and a missing binding for a real consumer is a failure.
        for role in secret.identities:
            member = f"serviceAccount:{accounts.get(role, '')}"
            if accounts.get(role) and member not in members:
                missing.append(f"{secret.name} for {accounts[role]}")
    if missing:
        return CheckResult(
            "fail",
            "runtime identities cannot read: " + "; ".join(missing),
            f"the bindings are Terraform's: sobres deploy cloud-run plan --project {dep.project} "
            f"--env {dep.environment} --image <digest>  then apply",
            detail={"missing": missing},
        )
    return CheckResult(
        "ok",
        f"{len(consumers)} runtime identities hold {ACCESSOR_ROLE} on {checked} secrets",
        detail={"consumers": consumers},
    )


declare_check(Check("deployed:secret-access", "deployed", _deployed_secret_access, cloud=True))


def _deployed_jobs(ctx: Any) -> CheckResult:
    deployed = deployed_for(ctx)
    if deployed.skip or deployed.deployment is None:
        return CheckResult("skip", deployed.skip or "nothing deployed")
    dep = deployed.deployment
    jobs = {k: str(v) for k, v in dict(deployed.outputs.get("job_names") or {}).items()}
    if not jobs:
        return CheckResult("skip", "no jobs recorded")
    problems: list[str] = []
    summary: list[str] = []
    for role, name in sorted(jobs.items()):
        described = dep.tools.gcloud(
            "run",
            "jobs",
            "describe",
            name,
            f"--project={dep.project}",
            f"--region={dep.region}",
            "--format=json",
        )
        if not described.ok:
            problems.append(f"{name} missing")
            continue
        executions = dep.tools.gcloud(
            "run",
            "jobs",
            "executions",
            "list",
            f"--job={name}",
            f"--project={dep.project}",
            f"--region={dep.region}",
            "--limit=1",
            "--format=json",
        )
        try:
            latest = json.loads(executions.stdout or "[]") if executions.ok else []
        except ValueError:
            latest = []
        if not latest:
            summary.append(f"{role}: no execution yet")
            continue
        status = latest[0].get("status", {})
        failed = int(status.get("failedCount", 0) or 0)
        succeeded = int(status.get("succeededCount", 0) or 0)
        if failed and not succeeded:
            problems.append(f"{name} last execution failed")
        else:
            summary.append(f"{role}: last execution succeeded")
    if problems:
        first = next(iter(jobs.values()))
        return CheckResult(
            "fail" if any(p.endswith("missing") for p in problems) else "warn",
            "; ".join(problems),
            f"logs: gcloud run jobs executions list --job={first} --project={dep.project} "
            f"--region={dep.region}  (re-apply if a job is missing)",
        )
    return CheckResult("ok", "; ".join(summary), detail={"jobs": jobs})


declare_check(Check("deployed:jobs", "deployed", _deployed_jobs, cloud=True))


def _deployed_schedules(ctx: Any) -> CheckResult:
    deployed = deployed_for(ctx)
    if deployed.skip or deployed.deployment is None:
        return CheckResult("skip", deployed.skip or "nothing deployed")
    dep = deployed.deployment
    jobs = {k: str(v) for k, v in dict(deployed.outputs.get("job_names") or {}).items()}
    if not jobs:
        return CheckResult("skip", "no schedules recorded")
    problems: list[str] = []
    states: list[str] = []
    for role, name in sorted(jobs.items()):  # schedules share the job names by design
        described = dep.tools.gcloud(
            "scheduler",
            "jobs",
            "describe",
            name,
            f"--project={dep.project}",
            f"--location={dep.region}",
            "--format=json",
        )
        if not described.ok:
            problems.append(f"{name} missing")
            continue
        try:
            document = json.loads(described.stdout or "{}")
        except ValueError:
            document = {}
        state = str(document.get("state", "UNKNOWN"))
        if state != "ENABLED":
            problems.append(f"{name} is {state}")
        else:
            states.append(f"{role}: {document.get('schedule', '?')} {document.get('timeZone', '')}")
    if problems:
        return CheckResult(
            "warn",
            "; ".join(problems),
            f"resume: gcloud scheduler jobs resume <name> --project={dep.project} "
            f"--location={dep.region}  (re-apply if one is missing)",
        )
    return CheckResult("ok", "; ".join(states))


declare_check(Check("deployed:schedules", "deployed", _deployed_schedules, cloud=True))


def _deployed_drift(ctx: Any) -> CheckResult:
    deployed = deployed_for(ctx)
    if deployed.deployment is None or not deployed.outputs:
        return CheckResult("skip", deployed.skip or "nothing deployed")
    dep = deployed.deployment
    changes = dep.drift()
    if changes is None:
        return CheckResult("skip", "no applied plan recorded here")
    if not changes:
        return CheckResult(
            "ok", f"no drift: live resources match the last apply in {dep.environment}"
        )
    listed = "; ".join(f"{k}: {', '.join(v)}" for k, v in sorted(changes.items()))
    return CheckResult(
        "warn",
        f"drift since the last apply: {listed}",
        f"review and reconcile: sobres deploy cloud-run plan --project {dep.project} "
        f"--env {dep.environment} --image <digest>  then apply",
        detail={"changes": changes},
    )


declare_check(Check("deployed:drift", "deployed", _deployed_drift, cloud=True))

DEPLOYED_CHECKS: tuple[str, ...] = (
    "deployed:service",
    "deployed:health",
    "deployed:secret-access",
    "deployed:jobs",
    "deployed:schedules",
    "deployed:drift",
)


def preflight_reports(
    ctx: Any, *, only: tuple[str, ...] = CLOUD_CHECKS, offline: bool = False
) -> list[CheckReport]:
    """The cloud checks, as the deployment commands run them before any Terraform call."""
    from sobres.doctor import run_checks

    return run_checks(ctx, cloud=True, offline=offline, only=list(only))


SECURE_STORAGE_NOTE = (
    "It will be stored securely in Google Secret Manager in your project ({name} in {project}): "
    "encrypted at rest, read only by the deployed service's own identity, never written to "
    "this machine, a log, a flag or Terraform state."
)


def is_interactive(ctx: Any) -> bool:
    return bool(getattr(ctx, "prompt", None) is not None or getattr(ctx, "interactive", False))


def offer_missing_secrets(
    ctx: Any,
    project: str,
    *,
    only: tuple[CloudSecret, ...] = SECRETS,
    tools: CloudTools | None = None,
) -> list[str]:
    """At a terminal, ask for each missing secret and forward it to Secret Manager.

    Explains where the value goes before asking, prompts without echo, and never keeps
    the value. Optional secrets may be skipped with an empty answer; a required one that
    is skipped is left missing for the caller to report. Returns the settings stored.
    """
    if not is_interactive(ctx):
        return []
    tools = tools or tools_for(ctx)
    stored: list[str] = []
    for secret in only:
        if secret_status(tools, project, secret).present:
            continue
        ctx.note("")
        ctx.note(
            f"{secret.setting.key} is not in Secret Manager in {project}"
            + ("" if secret.required else " (optional)")
            + f": {secret.setting.description}"
        )
        ctx.note("  " + SECURE_STORAGE_NOTE.format(name=secret.name, project=project))
        if secret.setting.obtain:
            ctx.note(f"  obtain: {secret.setting.obtain}")
        label = f"  {secret.setting.key} (not echoed" + (
            ")" if secret.required else "; enter to skip)"
        )
        value = str(ctx.ask(label, secret=True)).strip()
        if not value:
            ctx.note(
                "  skipped"
                + (
                    "; the deployment needs it: run sobres secrets set "
                    f"{secret.setting.key} when you have it"
                    if secret.required
                    else ""
                )
            )
            continue
        version = add_secret_version(tools, project, secret, value)
        del value
        ctx.note(f"  stored as {secret.name} version {version} in project {project}")
        stored.append(secret.setting.key)
    return stored


def require_preflight(ctx: Any, *, need_secrets: bool = True) -> list[CheckReport]:
    """The deploy stage's gate: every prerequisite, or exit 3 listing each with its fix.

    A missing secret at a terminal is asked for first (and stored in Secret Manager)
    rather than reported; without a terminal it is reported with the fix. A destroy does
    not need the secrets, so it neither asks for nor requires them.
    """
    secret_checks = tuple(f"cloud:secret:{s.setting.key}" for s in SECRETS)
    compute_only = secret_checks + COMPUTE_CHECKS
    only = CLOUD_CHECKS if need_secrets else tuple(c for c in CLOUD_CHECKS if c not in compute_only)
    reports = preflight_reports(ctx, only=only)
    project = ctx.config.get(GCP_PROJECT.key)
    missing = [r for r in reports if r.name in secret_checks and r.status in ("fail", "warn")]
    if need_secrets and missing and project and is_interactive(ctx):
        wanted = tuple(
            s for s in SECRETS if f"cloud:secret:{s.setting.key}" in {r.name for r in missing}
        )
        if offer_missing_secrets(ctx, str(project), only=wanted):
            reports = preflight_reports(ctx, only=only)
    failed = [r for r in reports if r.status == "fail"]
    if failed:
        lines = "; ".join(f"{r.name}: {r.message}" for r in failed)
        fixes = " | ".join(f"{r.name} → {r.fix_hint}" for r in failed if r.fix_hint)
        raise ConfigurationError(f"cloud preflight failed: {lines}", hint=fixes)
    return reports


def informational_reports(deployment: Deployment) -> list[CheckReport]:
    """OH9: the workload envelope and the cost assumptions, stated before any spend."""
    rows = [
        CheckReport(
            "environment",
            "deployment",
            "ok",
            f"{deployment.environment} in {deployment.project} ({deployment.region}); "
            f"state gs://{deployment.state_bucket}/{deployment.state_prefix}",
            None,
            detail={
                "environment": deployment.environment,
                "project": deployment.project,
                "region": deployment.region,
                "state_bucket": deployment.state_bucket,
            },
        ),
        CheckReport(
            "module",
            "deployment",
            "ok",
            f"terraform module {MODULE_DIR.name}/ ({len(list(MODULE_DIR.glob('*.tf')))} files)",
            None,
            detail={"module": str(MODULE_DIR)},
        ),
    ]
    for name, text in WORKLOAD_LIMITS.items():
        rows.append(CheckReport(f"workload:{name}", "deployment", "ok", text, None))
    rows.append(
        CheckReport(
            "billing",
            "deployment",
            "warn",
            COST_ASSUMPTIONS,
            "set 50/80/100% budget alerts in the console; application quotas cap spend, "
            "alerts do not",
        )
    )
    return rows
