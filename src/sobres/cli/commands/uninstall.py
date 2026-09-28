"""``sobres uninstall`` — remove what sobres wrote on this machine, then the package.

pip runs no package code on uninstall (wheels have no uninstall hook), so ``pip
uninstall sobres`` alone leaves the config file with the API keys and the SQLite
database behind. This command removes them first, by exact path, and then runs the
uninstall command for whichever installer put sobres here. Nothing remote is touched:
Secret Manager, buckets and Firestore belong to ``sobres deploy cloud-run destroy``.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from pydantic import Field

from sobres.cli.commands.secrets import terminal_only
from sobres.cli.context import Context
from sobres.config import user_config_dir, user_data_dir
from sobres.core.errors import UsageError
from sobres.doctor import UNINSTALL_ARGV, UNINSTALL_COMMANDS, detect_installer
from sobres.observability.logging import release_log_file
from sobres.registry import Params, register
from sobres.results import MessageResult
from sobres.settings import LOG_FILE

SQLITE_SIDECARS = ("-wal", "-shm", "-journal")
LOG_ROTATIONS = 5  # RotatingFileHandler backupCount in observability.logging


class UninstallParams(Params):
    yes: bool = Field(default=False, description="Skip the confirmation prompt.")
    dry_run: bool = Field(
        default=False,
        description="List what would be removed and the package command; change nothing.",
    )
    keep_data: bool = Field(
        default=False, description="Keep the database and its backups; remove the rest."
    )
    files_only: bool = Field(
        default=False, description="Remove the files but leave the package installed."
    )


@dataclass(frozen=True)
class Target:
    path: Path
    what: str


def sqlite_file(url: str) -> Path | None:
    """The database file a ``sqlite:///`` URL names, or None for any other backend."""
    if not url.startswith("sqlite:"):
        return None
    rest = url.split("://", 1)[1]
    rest = rest[1:] if rest.startswith("/") else rest
    return None if rest in ("", ":memory:") else Path(rest)


def plan(ctx: Context, *, keep_data: bool) -> tuple[list[Target], list[str]]:
    """Every existing path to remove, and what is deliberately left alone."""
    targets: list[Target] = []
    untouched: list[str] = []
    config = ctx.config
    if config.path.exists():
        targets.append(Target(config.path, "config file (API keys and settings)"))
    terraform = config.path.parent / "terraform"
    if terraform.is_dir():
        targets.append(Target(terraform, "local Terraform working directory (saved plans)"))
    database = sqlite_file(config.db_url)
    if database is None:
        scheme = config.db_url.split(":", 1)[0]
        untouched.append(f"{scheme} database: not on this machine, not touched")
    elif keep_data:
        untouched.append(f"database {database}: kept (--keep-data)")
    else:
        for path in [database, *(database.with_name(database.name + s) for s in SQLITE_SIDECARS)]:
            if path.exists():
                targets.append(Target(path, "database"))
        for backup in sorted(database.parent.glob(f"{database.name}.bak-*")):
            targets.append(Target(backup, "database backup"))
    log_file = config.get(LOG_FILE.key)
    if log_file:
        base = Path(str(log_file)).expanduser()
        for path in [
            base,
            *(base.with_name(f"{base.name}.{n}") for n in range(1, LOG_ROTATIONS + 1)),
        ]:
            if path.exists():
                targets.append(Target(path, "log file"))
    if config.cloud_mode:
        untouched.append(
            "cloud resources (Secret Manager, buckets, Firestore): not touched; remove them "
            "with sobres deploy cloud-run destroy"
        )
    return targets, untouched


def _remove(target: Target) -> None:
    if target.path.is_dir() and not target.path.is_symlink():
        shutil.rmtree(target.path)
    else:
        target.path.unlink(missing_ok=True)


def _remove_empty_default_dirs() -> list[Path]:
    """The directories sobres created, only once nothing is left in them."""
    removed = []
    for directory in dict.fromkeys((user_config_dir(), user_data_dir())):
        if directory.is_dir() and not any(directory.iterdir()):
            directory.rmdir()
            removed.append(directory)
    return removed


@register(
    "uninstall",
    "Remove the config file, API keys and local database, then uninstall the package.",
    result=MessageResult,
    emits_data=False,
)
def uninstall(p: UninstallParams, ctx: Context) -> MessageResult:
    terminal_only(ctx, "uninstall")
    targets, untouched = plan(ctx, keep_data=p.keep_data)
    installer = detect_installer(dict(ctx.environ))
    package_step = None if p.files_only else UNINSTALL_COMMANDS.get(installer)
    ctx.note("sobres uninstall will remove:" if targets else "no local sobres files found")
    for target in targets:
        ctx.note(f"  {target.path}  ({target.what})")
    for line in untouched:
        ctx.note(f"  left alone: {line}")
    if p.files_only:
        ctx.note("  package: left installed (--files-only)")
    elif installer == "container":
        ctx.note("  package: running in the container; remove the container and its volume")
    else:
        ctx.note(f"  then: {package_step}")
    detail = {
        "paths": [str(t.path) for t in targets],
        "untouched": untouched,
        "installer": installer,
        "package_command": package_step,
    }
    if p.dry_run:
        return MessageResult(message="dry run: nothing was removed", detail=detail)
    if not p.yes:
        if not ctx.interactive and ctx.confirm is None:
            raise UsageError(
                "sobres uninstall deletes files and needs confirmation; nothing was removed",
                hint="run it in a terminal, or pass --yes",
            )
        if not ctx.ask_confirm(
            "remove these and uninstall sobres? This cannot be undone.", default=False
        ):
            raise UsageError(
                "uninstall cancelled; nothing was removed",
                hint="sobres uninstall --dry-run lists it",
            )
    ctx.close()  # release the database file before deleting it
    release_log_file()  # and the log file: Windows cannot delete a file held open
    for target in targets:
        _remove(target)
    removed_dirs = _remove_empty_default_dirs()
    detail["removed_dirs"] = [str(d) for d in removed_dirs]
    removed = f"removed {len(targets)} path{'s' if len(targets) != 1 else ''}"
    if package_step is None:
        return MessageResult(message=removed, detail=detail)
    if sys.platform == "win32":  # pragma: no cover - the running sobres.exe is locked there
        return MessageResult(message=f"{removed}; now run: {package_step}", detail=detail)
    completed = subprocess.run(UNINSTALL_ARGV[installer], check=False)
    if completed.returncode != 0:
        raise UsageError(
            f"{removed}, but the package command exited {completed.returncode}",
            hint=f"run it yourself: {package_step}",
        )
    return MessageResult(message=f"{removed}; sobres is uninstalled", detail=detail)
