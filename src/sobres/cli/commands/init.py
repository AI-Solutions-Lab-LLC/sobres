"""``sobres init`` — the guided setup wizard over the settings registry.

Walks every declared setting in order, shows its description and where to
obtain it, prompts (no echo for secrets), offers live verification with
consent, sets up storage, writes the config file at 0600, runs doctor, and
prints one runnable first command. Re-running with no changes leaves the file
byte-identical. ``--non-interactive`` takes values from flags and environment
only and exits 3 naming any missing required value.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import Field

from sobres import cloud
from sobres.cli.commands.doctor import DoctorReport, build_report
from sobres.cli.context import Context
from sobres.config import display_value, ensure_secret_mode, read_config_file, write_config_file
from sobres.core.errors import ConfigurationError, UsageError
from sobres.doctor import run_checks
from sobres.registry import Params, register
from sobres.settings import (
    ALPACA_ENVIRONMENT,
    ALPACA_KEY_ID,
    ALPACA_SECRET_KEY,
    DB_URL,
    GCP_PROJECT,
    GCP_REGION,
    SECRETS_BACKEND,
    Setting,
    all_settings,
)

Mode = Literal["local", "cloud"]
MODE_SETTINGS = (SECRETS_BACKEND.key, GCP_PROJECT.key, GCP_REGION.key)


class InitParams(Params):
    mode: Mode | None = Field(
        default=None,
        description=(
            "Where sobres runs: local (SQLite and API keys in the 0600 config file on this "
            "machine) or cloud (API keys in Secret Manager in your Google Cloud project, the "
            "hosted profile deployed with `sobres deploy cloud-run`). Asked first when omitted."
        ),
    )
    non_interactive: bool = Field(
        default=False,
        description="Take values from flags and the environment only; never prompt.",
    )
    verify: bool = Field(
        default=True,
        description="Offer to verify keys with one live request (--no-verify to skip).",
    )
    offline: bool = Field(
        default=False, description="Skip network checks in the closing doctor run."
    )
    web: bool = Field(
        default=False,
        description="Open the settings page in the browser instead (sobres open settings).",
    )
    advanced: bool = Field(
        default=False,
        description="Also walk advanced settings (backend, logging, tracing); off by default.",
    )
    set_values: list[str] = Field(
        default_factory=list,
        alias="set",
        description="key=value pairs to apply without prompting, e.g. --set fred_api_key=ABC.",
    )


class InitReport(DoctorReport):
    mode: str = "local"
    config_path: str = ""
    db_location: str = ""
    first_command: str = ""
    changed: list[str] = Field(default_factory=list)

    def header_lines(self) -> list[str]:
        return [
            f"mode: {self.mode}",
            f"config: {self.config_path}",
            f"database: {self.db_location}",
            f"changed: {', '.join(self.changed) or 'nothing'}",
            f"try next: {self.first_command}",
        ]


def _parse_set(values: list[str]) -> dict[str, str]:
    out: dict[str, str] = {}
    for item in values:
        key, sep, value = item.partition("=")
        if not sep:
            raise ConfigurationError(f"--set expects key=value, got {item!r}")
        out[key.strip()] = value.strip()
    return out


def _prompt_setting(setting: Setting, current: Any, ctx: Context, *, verify: bool) -> str | None:
    """Return the value to store (None to leave as is / unset)."""
    ctx.note("")
    ctx.note(f"{setting.key} — {setting.description}")
    if setting.pitch:
        ctx.note(f"  why: {setting.pitch}")
    if setting.obtain:
        ctx.note(f"  obtain: {setting.obtain}")
    if setting.affects:
        ctx.note(f"  needed by: {', '.join(setting.affects)}")
    if setting.choices:
        ctx.note(f"  one of: {', '.join(setting.choices)}")
    shown = display_value(setting, current)
    if current not in (None, ""):
        ctx.note(f"  current: {shown}")
    if current not in (None, "") and not ctx.ask_confirm(
        f"  current value {shown}; replace it?", default=False
    ):
        return str(current)
    label = f"  {setting.key}" + ("" if setting.required else " (enter to skip)")
    while True:
        answer = ctx.ask(label, secret=setting.secret)
        if answer == "":
            if setting.required:
                ctx.note("  a value is required")
                continue
            if setting.affects:
                ctx.note(f"  skipped; without it: {', '.join(setting.affects)} will not work")
            return None if current in (None, "") else str(current)
        try:
            setting.coerce(answer)
        except ConfigurationError as exc:
            ctx.note(f"  {exc.message}")
            continue
        if (
            setting.validate_live is not None
            and verify
            and ctx.ask_confirm("  verify it with one request now?", default=True)
        ):
            outcome = setting.validate_live(answer)
            ctx.note(f"  {outcome.message}")
            if not outcome.ok:
                choice = ctx.ask("  [r]etry, [k]eep anyway, or [s]kip", default="s").lower()[:1]
                if choice == "r":
                    continue
                if choice == "k":
                    return answer
                return None if current in (None, "") else str(current)
        return answer


def essential_keys() -> list[Setting]:
    """The API keys a user supplies themselves: the secrets `init` asks for by default."""
    return [s for s in all_settings() if s.secret and not s.advanced]


def verify_alpaca_pair(values: dict[str, Any], ctx: Context) -> None:
    """A key id proves nothing alone; with its secret, one ``GET /v2/account`` does."""
    key_id, secret = values.get(ALPACA_KEY_ID.key), values.get(ALPACA_SECRET_KEY.key)
    if not key_id or not secret:
        return
    environment = str(values.get(ALPACA_ENVIRONMENT.key) or ALPACA_ENVIRONMENT.default)
    if not ctx.ask_confirm(
        f"  verify the Alpaca pair against your {environment} account with one request now?",
        default=True,
    ):
        return
    outcome = ctx.verify_broker_credentials(str(key_id), str(secret), environment)
    ctx.note(f"  {outcome.message}")
    if not outcome.ok:
        ctx.note(
            "  kept as entered; fix it with: sobres doctor --keys  "
            "(paper and live keys are different pairs)"
        )


def prompt_for_keys(ctx: Context, settings: list[Setting], *, verify: bool = True) -> list[str]:
    """Ask for each key without echo and store it where `init` would; return what changed.

    Local mode writes the 0600 config file. `sobres doctor` calls this for keys it finds
    missing, so an upgrade that adds a key needs no second setup pass.
    """
    values: dict[str, Any] = dict(read_config_file(ctx.config.path))
    changed: list[str] = []
    for setting in settings:
        new = _prompt_setting(setting, values.get(setting.key), ctx, verify=verify)
        if new is not None and values.get(setting.key) != new:
            values[setting.key] = new
            changed.append(setting.key)
    if verify and {ALPACA_KEY_ID.key, ALPACA_SECRET_KEY.key} & set(changed):
        verify_alpaca_pair({**_resolved_values(ctx), **values}, ctx)
    if changed:
        write_config_file(ctx.config.path, values)
    return changed


def _resolved_values(ctx: Context) -> dict[str, Any]:
    return {r.setting.key: r.value for r in ctx.config.items()}


def _current_mode(values: dict[str, Any], explicit: dict[str, str], ctx: Context) -> Mode:
    backend = explicit.get(SECRETS_BACKEND.key) or values.get(SECRETS_BACKEND.key)
    if backend is None:
        backend = ctx.config.get(SECRETS_BACKEND.key)
    return "cloud" if str(backend or "file") == "gcp" else "local"


def _ask_mode(ctx: Context, current: Mode) -> Mode:
    """The first question of the wizard: where will sobres run?"""
    ctx.note("")
    ctx.note("Where will sobres run? One or the other: everything local, or everything cloud.")
    ctx.note(
        "  local  — everything stays on this machine: a SQLite database and API keys in the "
        "config file (mode 0600); nothing touches Google Cloud"
    )
    ctx.note(
        "  cloud  — everything goes to Google Cloud: API keys stored securely in Secret "
        "Manager in your project, portfolios and runs in the hosted profile you deploy from "
        "this terminal with `sobres deploy cloud-run`; this machine keeps no database"
    )
    ctx.note(f"  current: {current}")
    while True:
        answer = ctx.ask("  [l]ocal or [c]loud (enter to keep current)", default="").strip()
        letter = answer.lower()[:1]
        if letter == "":
            return current
        if letter == "l":
            return "local"
        if letter == "c":
            return "cloud"
        ctx.note("  answer l or c")


def _ask_required(
    setting: Setting, current: Any, ctx: Context, *, validate: Any = None, example: str = ""
) -> str:
    """Prompt until a valid non-empty value arrives (cloud mode needs project and region)."""
    ctx.note("")
    ctx.note(f"{setting.key} — {setting.description}")
    if setting.obtain:
        ctx.note(f"  obtain: {setting.obtain}")
    if example:
        ctx.note(f"  for example: {example}")
    if current not in (None, ""):
        ctx.note(f"  current: {current}")
    label = f"  {setting.key}" + (" (enter to keep current)" if current not in (None, "") else "")
    while True:
        answer = str(ctx.ask(label, secret=False)).strip()
        if answer == "" and current not in (None, ""):
            return str(current)
        if answer == "":
            ctx.note("  a value is required in cloud mode")
            continue
        try:
            setting.coerce(answer)
            return str(validate(answer)) if validate is not None else answer
        except (ConfigurationError, UsageError) as exc:
            ctx.note(f"  {exc.message}")


def _apply_mode(
    mode: Mode,
    values: dict[str, Any],
    explicit: dict[str, str],
    ctx: Context,
    changed: list[str],
    *,
    interactive: bool,
) -> None:
    """Record the choice: the secrets backend, and in cloud mode the project and region."""
    backend = "gcp" if mode == "cloud" else "file"
    if SECRETS_BACKEND.key not in explicit and values.get(SECRETS_BACKEND.key, "file") != backend:
        values[SECRETS_BACKEND.key] = backend
        changed.append(SECRETS_BACKEND.key)
    if mode != "cloud":
        return
    if str(values.get(DB_URL.key) or "").startswith("sqlite:"):
        values.pop(DB_URL.key)  # all cloud: no local database stays configured
        changed.append(DB_URL.key)
        ctx.note(f"  {DB_URL.key} removed from the config file: cloud mode keeps no local database")
    for setting, validate, example in (
        (GCP_PROJECT, cloud.validate_project_id, "my-research-lab-42"),
        (GCP_REGION, None, "us-central1"),
    ):
        if setting.key in explicit:
            continue
        current = values.get(setting.key) or ctx.config.get(setting.key)
        if interactive:
            new = _ask_required(setting, current, ctx, validate=validate, example=example)
        elif current not in (None, ""):
            new = str(current)
        else:
            raise ConfigurationError(
                f"cloud mode needs {setting.key} and it is not set",
                hint=f"set {setting.env} in the environment or pass --set {setting.key}=<value>",
            )
        if values.get(setting.key) != new:
            values[setting.key] = new
            changed.append(setting.key)


def _cloud_project(values: dict[str, Any], explicit: dict[str, str], ctx: Context) -> str | None:
    """The Secret Manager project when the setup is in gcp mode, else None.

    Read from this run's values first so `sobres init --advanced` that switches the
    backend forwards the keys asked afterwards; otherwise from the resolved config.
    """
    backend = explicit.get(SECRETS_BACKEND.key) or values.get(SECRETS_BACKEND.key)
    if backend is None:
        backend = ctx.config.get(SECRETS_BACKEND.key)
    if str(backend or "file") != "gcp":
        return None
    project = explicit.get(GCP_PROJECT.key) or values.get(GCP_PROJECT.key)
    if project is None:
        project = ctx.config.get(GCP_PROJECT.key)
    return str(project) if project else None


def _cloud_secret(
    setting: Setting, values: dict[str, Any], ctx: Context, project: str, changed: list[str]
) -> None:
    """In gcp mode a secret setting goes to Secret Manager, never into the file."""
    secret = cloud.secret_for(setting.key)
    tools = cloud.tools_for(ctx)
    if values.get(setting.key) not in (None, ""):
        ctx.note("")
        ctx.note(f"{setting.key} is in the config file, and {SECRETS_BACKEND.key} is gcp.")
        ctx.note("  " + cloud.SECURE_STORAGE_NOTE.format(name=secret.name, project=project))
        if ctx.ask_confirm(
            "  move it to Secret Manager and remove it from the file?", default=True
        ):
            version = cloud.add_secret_version(tools, project, secret, str(values.pop(setting.key)))
            changed.append(setting.key)
            ctx.note(f"  stored as {secret.name} version {version}; removed from the file")
        return
    status = cloud.secret_status(tools, project, secret)
    if status.present:
        ctx.note("")
        ctx.note(
            f"{setting.key}: present in Secret Manager as {secret.name} "
            f"(version {status.latest_version})"
        )
        if ctx.ask_confirm("  replace it with a new version?", default=False):
            value = str(ctx.ask(f"  {setting.key} (not echoed)", secret=True)).strip()
            if value:
                version = cloud.add_secret_version(tools, project, secret, value)
                del value
                ctx.note(f"  stored as {secret.name} version {version}")
        return
    cloud.offer_missing_secrets(ctx, project, only=(secret,), tools=tools)


@register(
    "init",
    "Guided setup: the essentials by default, everything with --advanced; ends by running doctor.",
    result=InitReport,
    human_default=True,
)
def init(p: InitParams, ctx: Context) -> InitReport:
    if p.web:
        from sobres.cli.commands.serve import OpenParams, open_view

        opened = open_view(OpenParams(target=["settings"]), ctx)
        return InitReport(
            checks=[],
            summary={"ok": 0, "warn": 0, "fail": 0, "skip": 0},
            exit_code=0,
            config_path=str(ctx.config.path),
            db_location="",
            first_command=opened.summary_line(),
            changed=[],
        )
    existing = read_config_file(ctx.config.path)
    values: dict[str, Any] = dict(existing)
    explicit = _parse_set(p.set_values)
    changed: list[str] = []
    # There is no terminal to prompt on inside the container image.
    interactive = ctx.interactive and not p.non_interactive and not ctx.config.get("container")
    current_mode = _current_mode(values, explicit, ctx)
    mode: Mode = p.mode or (_ask_mode(ctx, current_mode) if interactive else current_mode)
    _apply_mode(mode, values, explicit, ctx, changed, interactive=interactive)
    skipped_advanced = 0
    for setting in all_settings():
        settled = MODE_SETTINGS if mode == "cloud" else (SECRETS_BACKEND.key,)
        if setting.key in settled and setting.key not in explicit:
            continue  # settled by the mode question above, never asked twice
        if interactive and setting.advanced and not p.advanced and setting.key not in explicit:
            skipped_advanced += 1  # neither prompted nor written; an existing value survives
            continue
        cloud_project = _cloud_project(values, explicit, ctx)
        is_cloud_secret = setting.secret and setting.key != DB_URL.key and cloud_project is not None
        if setting.key in explicit:
            if is_cloud_secret:
                raise UsageError(
                    f"--set {setting.key} is refused: {SECRETS_BACKEND.key} is gcp and a "
                    "secret is never taken as an argument or written to the file",
                    hint=f"run: sobres secrets set {setting.key}  (prompted without echo, "
                    "stored in Secret Manager)",
                )
            setting.coerce(explicit[setting.key])
            if values.get(setting.key) != explicit[setting.key]:
                values[setting.key] = explicit[setting.key]
                changed.append(setting.key)
            continue
        if not interactive:
            if is_cloud_secret:
                continue  # never into the file; `sobres secrets set` or a terminal run stores it
            env_value = next(
                (ctx.environ[n] for n in setting.env_names if ctx.environ.get(n)), None
            )
            if env_value is not None and values.get(setting.key) != env_value:
                values[setting.key] = env_value
                changed.append(setting.key)
            if setting.required and values.get(setting.key) in (None, ""):
                raise ConfigurationError(
                    f"required setting {setting.key} is not set",
                    hint=(
                        f"set {setting.env} in the environment or pass --set {setting.key}=<value>"
                    ),
                )
            continue
        if is_cloud_secret and cloud_project is not None:
            _cloud_secret(setting, values, ctx, cloud_project, changed)
            continue
        new = _prompt_setting(setting, values.get(setting.key), ctx, verify=p.verify)
        if new is None:
            if setting.key in values:
                values.pop(setting.key)
                changed.append(setting.key)
        elif values.get(setting.key) != new:
            values[setting.key] = new
            changed.append(setting.key)
    alpaca_changed = {ALPACA_KEY_ID.key, ALPACA_SECRET_KEY.key} & set(changed)
    if (
        interactive
        and p.verify
        and alpaca_changed
        and _cloud_project(values, explicit, ctx) is None
    ):
        verify_alpaca_pair(values, ctx)
    if skipped_advanced:
        ctx.note("")
        ctx.note(
            f"{skipped_advanced} advanced settings were not asked; run `sobres init --advanced` "
            "or `sobres config set <key> <value>` to change them"
        )
    if mode == "cloud":
        project = values.get(GCP_PROJECT.key) or ctx.config.get(GCP_PROJECT.key)
        ctx.note("")
        ctx.note(
            f"cloud mode: API keys live in Secret Manager in {project}; next, from this "
            f"terminal: sobres doctor --cloud, then sobres deploy cloud-run check --project "
            f"{project} --env poc"
        )
    if changed or not ctx.config.path.exists():
        write_config_file(ctx.config.path, values)
    else:
        ensure_secret_mode(ctx.config.path)
    # Re-resolve so storage setup and doctor see what was just written.
    fresh = Context.build(
        environ=ctx.environ,
        config_path=ctx.config.path,
        sources=ctx.sources,
        interactive=ctx.interactive,
        stderr=ctx.stderr,
        clock=ctx.clock,
    )
    try:
        if mode == "cloud":
            db_location = "none (cloud mode: state lives in the hosted profile)"
        else:
            db_location = fresh.storage.location
        reports = run_checks(fresh, offline=p.offline)
    finally:
        fresh.close()
    report = build_report(reports, strict=False)
    ctx.pending_exit_code = report.exit_code
    first = (
        "sobres doctor --cloud"
        if mode == "cloud"
        else "sobres data macro DGS10 --start 2020-01-01"
        if values.get("fred_api_key")
        else "sobres data prices AAPL MSFT --start 2020-01-01"
    )
    return InitReport(
        checks=report.checks,
        summary=report.summary,
        exit_code=report.exit_code,
        mode=mode,
        config_path=str(ctx.config.path),
        db_location=db_location,
        first_command=first,
        changed=changed,
    )
