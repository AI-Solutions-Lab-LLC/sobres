"""``sobres deploy cloud-run`` — Terraform through the CLI, from a terminal only (0018 D4a).

``check`` is the preflight: the cloud doctor checks plus the environment, the
module, the workload envelope and the cost assumptions. ``plan`` verifies the
prerequisites, initialises remote state in the project's bucket, writes a
saved plan and prints its resource summary. ``apply`` applies exactly that
plan or refuses (no plan, a stale plan, local state, HTTP). ``destroy``
removes compute, schedules, IAM and secret bindings; the buckets and the
Firestore database go only with ``--include-data``, a second confirmation and
a recorded verified export.
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from pydantic import Field

from sobres import cloud
from sobres.cli.commands.doctor import DoctorReport, build_report
from sobres.cli.commands.secrets import terminal_only
from sobres.cli.context import Context
from sobres.config import resolve
from sobres.core.errors import UsageError
from sobres.registry import Params, register
from sobres.results import MessageResult
from sobres.settings import CLOUD_ENV, GCP_PROJECT

ENV_HELP = "Environment: smoke or poc (default: the cloud_env setting)."
PROJECT_HELP = (
    "Google Cloud project id to act on. Required on every deploy cloud-run command and "
    "never taken from a setting, so nothing deploys into a project nobody typed."
)


def _scoped(ctx: Context, project: str | None, env: str | None) -> Context:
    """A context whose configuration names exactly the project and environment typed.

    The cloud checks read ``gcp_project`` and ``cloud_env`` from the configuration; scoping
    them to the explicit arguments makes the checks, Terraform and the secret names agree.
    """
    chosen = cloud.resolve_project(ctx.config, project, deploying=True)
    environment = cloud.environment_for(ctx.config, env)
    config = resolve(
        {GCP_PROJECT.key: chosen, CLOUD_ENV.key: environment}, ctx.environ, path=ctx.config.path
    )
    return replace(ctx, config=config)


def _deployment(
    ctx: Context, env: str | None, project: str | None
) -> tuple[Context, cloud.Deployment]:
    scoped = _scoped(ctx, project, env)
    deployment = cloud.Deployment(
        scoped.config, cloud.tools_for(scoped), project=project, environment=env
    )
    return scoped, deployment


class CloudRunCheckParams(Params):
    project: str | None = Field(default=None, description=PROJECT_HELP)
    env: str | None = Field(default=None, description=ENV_HELP)
    offline: bool = Field(default=False, description="Skip the health probe of the service.")
    strict: bool = Field(default=False, description="Exit 1 on warnings as well as failures.")


@register(
    "deploy.cloud_run.check",
    "Diagnose before and after a deploy: prerequisites, secrets by name, the running "
    "service, health, runtime secret access, jobs, schedules, drift, limits and costs.",
    result=DoctorReport,
    human_default=True,
)
def check(p: CloudRunCheckParams, ctx: Context) -> DoctorReport:
    scoped, deployment = _deployment(ctx, p.env, p.project)
    reports = cloud.preflight_reports(
        scoped, only=cloud.CLOUD_CHECKS + cloud.DEPLOYED_CHECKS, offline=p.offline
    ) + cloud.informational_reports(deployment)
    report = build_report(reports, strict=p.strict)
    ctx.pending_exit_code = report.exit_code  # on the caller's context, which the CLI reads
    return report


class CloudRunPlanParams(Params):
    project: str | None = Field(default=None, description=PROJECT_HELP)
    env: str | None = Field(default=None, description=ENV_HELP)
    image: str | None = Field(
        default=None,
        description="Image to deploy, pinned by digest: <repository>@sha256:<64 hex>.",
    )


@register(
    "deploy.cloud_run.plan",
    "Verify prerequisites, then write a saved Terraform plan and print what it changes.",
    result=MessageResult,
    emits_data=False,
    example=(
        "deploy cloud-run plan --project <project-id> --env poc "
        "--image aisolutionslab/sobres@sha256:<digest>"
    ),
)
def plan(p: CloudRunPlanParams, ctx: Context) -> MessageResult:
    terminal_only(ctx, "deploy cloud-run plan")
    ctx, deployment = _deployment(ctx, p.env, p.project)
    if p.image is None:
        raise UsageError(
            "plan needs --image: the hosted profile deploys an immutable digest",
            hint=f"run: sobres deploy cloud-run plan --project {deployment.project} --env poc "
            "--image aisolutionslab/sobres@sha256:<digest>",
        )
    image = cloud.validate_image(p.image)
    cloud.require_preflight(ctx)
    deployment.prepare_module()
    deployment.init()
    record = deployment.plan(mode="deploy", image=image)
    lines = [
        f"plan for {deployment.environment} in {deployment.project} ({deployment.region}): "
        f"{record.summary()}",
    ]
    for action, addresses in sorted(record.changes.items()):
        lines.extend(f"  {action}: {address}" for address in addresses)
    lines.append(f"saved to {record.plan_file} (state serial {record.state_serial})")
    lines.append(
        f"review it, then: sobres deploy cloud-run apply --project {deployment.project} "
        f"--env {deployment.environment}  (applies exactly this plan)"
    )
    return MessageResult(message="\n".join(lines))


class CloudRunApplyParams(Params):
    project: str | None = Field(default=None, description=PROJECT_HELP)
    env: str | None = Field(default=None, description=ENV_HELP)


@register(
    "deploy.cloud_run.apply",
    "Apply the saved plan exactly; refuses a missing or stale plan.",
    result=MessageResult,
    emits_data=False,
    example="deploy cloud-run apply --project <project-id> --env poc",
)
def apply(p: CloudRunApplyParams, ctx: Context) -> MessageResult:
    terminal_only(ctx, "deploy cloud-run apply")
    ctx, deployment = _deployment(ctx, p.env, p.project)
    record = deployment.load_record()
    if record is None:
        raise UsageError(
            f"no saved plan for {deployment.environment}",
            hint=f"run: sobres deploy cloud-run plan --project {deployment.project} "
            f"--env {deployment.environment}  first",
        )
    cloud.require_preflight(ctx)
    deployment.prepare_module()
    deployment.init()
    outputs = deployment.apply(record)
    lines = [
        f"applied {record.mode} plan for {deployment.environment}: {record.summary()}",
    ]
    for key, value in sorted(outputs.items()):
        lines.append(f"  {key}: {value}")
    if not outputs:
        lines.append("  (no Terraform outputs)")
    lines.append(f"outputs recorded at {deployment.outputs_path}")
    return MessageResult(message="\n".join(lines))


class CloudRunDestroyParams(Params):
    project: str | None = Field(default=None, description=PROJECT_HELP)
    env: str | None = Field(default=None, description=ENV_HELP)
    confirm: str | None = Field(
        default=None,
        description="The project id, typed back (asked for interactively when omitted).",
    )
    include_data: bool = Field(
        default=False,
        description="Also remove the artifact bucket, backup bucket and Firestore database.",
    )
    confirm_data: str | None = Field(
        default=None,
        description="Second confirmation for --include-data: the project id again.",
    )
    export: Path | None = Field(
        default=None,
        description="A verified export taken before --include-data; its checksum is recorded.",
    )


def _confirm(ctx: Context, given: str | None, project: str, what: str) -> None:
    typed = given if given is not None else ctx.ask(f"type the project id to {what}")
    if typed.strip() != project:
        raise UsageError(
            "confirmation does not match the project id; nothing was removed",
            hint=f"type {project} exactly to {what}",
        )


@register(
    "deploy.cloud_run.destroy",
    "Remove compute, schedules and bindings; data resources only with --include-data.",
    result=MessageResult,
    emits_data=False,
    example="deploy cloud-run destroy --project <project-id> --env smoke",
)
def destroy(p: CloudRunDestroyParams, ctx: Context) -> MessageResult:
    terminal_only(ctx, "deploy cloud-run destroy")
    ctx, deployment = _deployment(ctx, p.env, p.project)
    export_sha: str | None = None
    if p.include_data:
        if p.export is None:
            raise UsageError(
                "--include-data needs --export <path>: a verified export taken first",
                hint="run: sobres db export --to <path>  then pass that file",
            )
        export_sha = cloud.verified_export(p.export)
    cloud.require_preflight(ctx, need_secrets=False)  # removing compute needs no secret
    deployment.prepare_module()
    deployment.init()
    lines: list[str] = []
    record = deployment.plan(mode="remove-compute", deploy_compute=False, protect_data=True)
    if not record.total_changes and not p.include_data:
        return MessageResult(message=f"nothing to destroy in {deployment.environment}")
    if record.total_changes:
        protected = cloud.data_resources_in(record.changes)
        if protected:
            raise UsageError(
                "the compute-only plan would remove data resources: " + ", ".join(protected),
                hint="this is a bug in the module; nothing was removed",
            )
        lines.append(f"resources removed from {deployment.environment}:")
        for action, addresses in sorted(record.changes.items()):
            lines.extend(f"  {action}: {address}" for address in addresses)
        _confirm(ctx, p.confirm, deployment.project, "remove them")
        deployment.apply(record)
    else:
        lines.append(f"no compute left in {deployment.environment}")
    kept = "the artifact bucket, backup bucket, Firestore database and state bucket stay"
    if not p.include_data:
        lines.append(kept)
        return MessageResult(message="\n".join(lines))
    unprotect = deployment.plan(mode="unprotect-data", deploy_compute=False, protect_data=False)
    if unprotect.total_changes:
        deployment.apply(unprotect)
    final = deployment.plan(mode="destroy", deploy_compute=False, protect_data=False, destroy=True)
    final.export_sha256 = export_sha
    deployment.save_record(final)
    if not final.total_changes:
        lines.append("nothing left to destroy; the state bucket stays")
        return MessageResult(message="\n".join(lines))
    lines.append("data resources removed with --include-data:")
    for action, addresses in sorted(final.changes.items()):
        lines.extend(f"  {action}: {address}" for address in addresses)
    lines.append(f"verified export {p.export} sha256 {export_sha}")
    _confirm(ctx, p.confirm_data, deployment.project, "remove the data resources too")
    deployment.apply(final)
    lines.append("the state bucket stays; a further plan reports nothing left to destroy")
    return MessageResult(message="\n".join(lines))
