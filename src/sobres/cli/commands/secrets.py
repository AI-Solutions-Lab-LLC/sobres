"""``sobres secrets`` — Secret Manager values by name, never on disk (0018 D4a).

``set`` prompts without echo (or reads one line from a pipe) and forwards the
value from memory to ``gcloud secrets versions add --data-file=-`` in the
configured project. The argument form is refused: a value on the command line
lands in shell history and process lists. ``list`` shows names and version
numbers only. Both are terminal commands.
"""

from __future__ import annotations

from typing import Any

from pydantic import Field

from sobres import cloud
from sobres.cli.context import Context
from sobres.core.errors import UsageError
from sobres.registry import Params, positional, register
from sobres.results import MessageResult, RecordsResult

PROJECT_HELP = (
    "Google Cloud project id holding the secrets (default: the gcp_project setting; "
    "a value that disagrees with it is refused)."
)


def terminal_only(ctx: Context, command: str) -> None:
    if ctx.surface == "api":
        raise UsageError(
            f"`sobres {command}` is a terminal command",
            hint="run it from a shell with your own gcloud identity",
        )


class SecretsSetParams(Params):
    setting: str = positional(description="Setting key, e.g. fred_api_key.")
    value: str | None = positional(
        default=None,
        description=(
            "Never pass the value here: it is asked for without echo, or read from a pipe."
        ),
    )
    project: str | None = Field(default=None, description=PROJECT_HELP)


def read_value(ctx: Context, secret: cloud.CloudSecret) -> str:
    """No-echo prompt on a terminal; one line from stdin when piped. Never an argument."""
    if ctx.prompt is not None or ctx.interactive:
        return ctx.ask(f"value for {secret.setting.key} (not echoed)", secret=True).strip()
    line: Any = ctx.stdin.readline()
    return str(line).rstrip("\r\n").strip()


@register(
    "secrets.set",
    "Store a secret in Secret Manager: prompted without echo, forwarded from memory.",
    result=MessageResult,
    emits_data=False,
    example="secrets set fred_api_key",
)
def secrets_set(p: SecretsSetParams, ctx: Context) -> MessageResult:
    terminal_only(ctx, "secrets set")
    if p.value is not None:
        raise UsageError(
            "a secret is never passed as an argument (it would land in shell history "
            "and process lists)",
            hint=(
                f"run: sobres secrets set {p.setting}  and type it at the prompt, or pipe it: "
                f"printf '%s' \"$VALUE\" | sobres secrets set {p.setting}"
            ),
        )
    secret = cloud.secret_for(p.setting)
    project = cloud.resolve_project(ctx.config, p.project)
    value = read_value(ctx, secret)
    if not value:
        raise UsageError(
            f"no value given for {secret.setting.key}",
            hint=f"type it at the prompt, or pipe it: printf '%s' \"$VALUE\" | "
            f"sobres secrets set {secret.setting.key}",
        )
    version = cloud.add_secret_version(cloud.tools_for(ctx), project, secret, value)
    del value
    return MessageResult(
        message=(
            f"{secret.setting.key} stored as {secret.name} version {version} in project "
            f"{project}; nothing was written locally"
        )
    )


class SecretsListParams(Params):
    project: str | None = Field(default=None, description=PROJECT_HELP)


@register(
    "secrets.list",
    "List the hosted profile's secrets by name with their newest version; never a value.",
    result=RecordsResult,
)
def secrets_list(p: SecretsListParams, ctx: Context) -> RecordsResult:
    project = cloud.resolve_project(ctx.config, p.project)
    tools = cloud.tools_for(ctx)
    rows = []
    for secret in cloud.SECRETS:
        status = cloud.secret_status(tools, project, secret)
        rows.append(
            {
                "setting": secret.setting.key,
                "secret": secret.name,
                "status": "present" if status.present else "missing",
                "version": status.latest_version if status.present else None,
                "required": secret.required,
                "consumer": secret.consumer,
            }
        )
    return RecordsResult(
        rows=rows, columns=["setting", "secret", "status", "version", "required", "consumer"]
    )
