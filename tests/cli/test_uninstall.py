"""``sobres uninstall`` — remove the local footprint, then the package (0020).

Scenarios: Uninstall lists, confirms and removes; Uninstall without a terminal needs
--yes; Uninstall dry run removes nothing; Uninstall keeps the database on request;
Uninstall never touches paths it does not own; Uninstall is terminal only.
"""

from __future__ import annotations

import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from sobres.cli.commands.uninstall import UninstallParams, sqlite_file, uninstall
from sobres.cli.context import Context
from sobres.core.errors import UsageError


def _footprint(cli: Callable[..., Any], env: dict[str, str], tmp_path: Path) -> dict[str, Path]:
    """A config file with a key, a database with sidecars and a backup, and a rotated log."""
    assert cli("config", "set", "fred_api_key", "SENTINEL-uninstall").exit_code == 0
    assert cli("portfolio", "list").exit_code == 0  # opens (creates) the database
    db = sqlite_file(env["SOBRES_DB_URL"])
    assert db is not None and db.exists()
    wal = db.with_name(db.name + "-wal")
    wal.write_text("", encoding="utf-8")
    backup = db.with_name(db.name + ".bak-20260928T000000Z")
    backup.write_text("", encoding="utf-8")
    logs = tmp_path / "logs"
    logs.mkdir()
    log, rotated = logs / "sobres.log", logs / "sobres.log.1"
    log.write_text("{}", encoding="utf-8")
    rotated.write_text("{}", encoding="utf-8")
    return {
        "config": Path(env["SOBRES_CONFIG_FILE"]),
        "db": db,
        "wal": wal,
        "backup": backup,
        "log": log,
        "rotated": rotated,
    }


@pytest.fixture
def calls(monkeypatch: pytest.MonkeyPatch) -> list[list[str]]:
    seen: list[list[str]] = []

    class _Done:
        returncode = 0

    monkeypatch.setattr(subprocess, "run", lambda argv, check: (seen.append(argv), _Done())[1])
    return seen


def test_uninstall_lists_confirms_and_removes(
    cli: Callable[..., Any], env: dict[str, str], tmp_path: Path, calls: list[list[str]]
) -> None:
    """Scenario: Uninstall lists, confirms and removes."""
    paths = _footprint(cli, env, tmp_path)
    logged = {"SOBRES_LOG_FILE": str(paths["log"])}
    result = cli("uninstall", "--yes", env_extra=logged)
    assert result.exit_code == 0, result.stderr
    for name, path in paths.items():
        assert str(path) in result.stderr, name  # listed before removal
        assert not path.exists(), name
    if sys.platform == "win32":  # the running sobres.exe is locked, so the step is printed
        assert calls == [] and "now run:" in result.stdout
    else:
        assert calls == [[sys.executable, "-m", "pip", "uninstall", "-y", "sobres"]]
        assert "sobres is uninstalled" in result.stdout
    assert "SENTINEL-uninstall" not in result.stdout + result.stderr


def test_uninstall_confirms_at_a_terminal(
    make_context: Callable[..., Context],
    cli: Callable[..., Any],
    env: dict[str, str],
    tmp_path: Path,
    calls: list[list[str]],
) -> None:
    paths = _footprint(cli, env, tmp_path)
    asked: list[str] = []
    ctx = make_context(confirm=lambda q: (asked.append(q), False)[1])
    ctx.interactive = True
    with pytest.raises(UsageError, match="nothing was removed"):
        uninstall(UninstallParams(), ctx)
    assert asked and "cannot be undone" in asked[0]
    assert paths["config"].exists() and paths["db"].exists() and calls == []


def test_uninstall_without_a_terminal_needs_yes(
    cli: Callable[..., Any], env: dict[str, str], tmp_path: Path, calls: list[list[str]]
) -> None:
    """Scenario: Uninstall without a terminal needs --yes."""
    paths = _footprint(cli, env, tmp_path)
    result = cli("uninstall")
    assert result.exit_code == 2 and "--yes" in result.stderr
    assert all(p.exists() for p in paths.values()) and calls == []


def test_uninstall_dry_run_removes_nothing(
    cli: Callable[..., Any], env: dict[str, str], tmp_path: Path, calls: list[list[str]]
) -> None:
    """Scenario: Uninstall dry run removes nothing."""
    paths = _footprint(cli, env, tmp_path)
    result = cli("uninstall", "--dry-run")
    assert result.exit_code == 0 and "dry run: nothing was removed" in result.stdout
    assert str(paths["config"]) in result.stderr and "pip uninstall -y sobres" in result.stderr
    assert all(p.exists() for p in paths.values()) and calls == []


def test_uninstall_keeps_the_database_on_request(
    cli: Callable[..., Any], env: dict[str, str], tmp_path: Path, calls: list[list[str]]
) -> None:
    """Scenario: Uninstall keeps the database on request."""
    paths = _footprint(cli, env, tmp_path)
    result = cli("uninstall", "--keep-data", "--files-only", "--yes")
    assert result.exit_code == 0, result.stderr
    assert not paths["config"].exists()
    assert paths["db"].exists() and paths["wal"].exists() and paths["backup"].exists()
    assert "kept (--keep-data)" in result.stderr and "left installed" in result.stderr
    assert calls == []


def test_uninstall_never_touches_paths_it_does_not_own(
    cli: Callable[..., Any], tmp_path: Path, calls: list[list[str]]
) -> None:
    """Scenario: Uninstall never touches paths it does not own."""
    shared = tmp_path / "shared"
    shared.mkdir()
    neighbour = shared / "notes.txt"
    neighbour.write_text("mine", encoding="utf-8")
    config = shared / "sobres.toml"
    remote = {
        "SOBRES_CONFIG_FILE": str(config),
        "SOBRES_DB_URL": "postgresql://user:hunter2@db.example/sobres",
    }
    assert cli("config", "set", "log_level", "INFO", env_extra=remote).exit_code == 0
    result = cli("uninstall", "--yes", "--files-only", env_extra=remote)
    assert result.exit_code == 0, result.stderr
    assert not config.exists()
    assert neighbour.exists() and shared.is_dir()
    assert "postgresql database: not on this machine, not touched" in result.stderr
    assert "hunter2" not in result.stdout + result.stderr


def test_uninstall_is_terminal_only(make_context: Callable[..., Context]) -> None:
    """Scenario: Uninstall is terminal only."""
    ctx = make_context(surface="api")
    ctx.config.path.parent.mkdir(parents=True, exist_ok=True)
    ctx.config.path.write_text('log_level = "INFO"\n', encoding="utf-8")
    with pytest.raises(UsageError, match="terminal command"):
        uninstall(UninstallParams(yes=True), ctx)
    assert ctx.config.path.exists()


@pytest.mark.skipif(
    sys.platform == "win32", reason="the package step is printed, not run, on Windows"
)
def test_a_failed_package_step_is_reported_with_the_command(
    cli: Callable[..., Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    class _Failed:
        returncode = 1

    monkeypatch.setattr(subprocess, "run", lambda argv, check: _Failed())
    result = cli("uninstall", "--yes")
    assert result.exit_code == 2 and "exited 1" in result.stderr
    assert "pip uninstall -y sobres" in result.stderr


def test_sqlite_file_parses_only_sqlite_urls() -> None:
    assert sqlite_file("sqlite:////abs/sobres.db") == Path("/abs/sobres.db")
    assert sqlite_file("sqlite:///:memory:") is None
    assert sqlite_file("postgresql://h/db") is None
    assert sqlite_file("firestore://p/d") is None


def test_the_log_file_is_released_before_it_is_removed(tmp_path: Path) -> None:
    """Windows cannot delete a file the process holds open (WinError 32)."""
    import logging

    from sobres.observability.logging import configure_logging, get_logger, release_log_file

    log = tmp_path / "logs" / "sobres.log"
    configure_logging("INFO", "json", log_file=log)
    get_logger("test").info("held open")
    assert any(isinstance(h, logging.FileHandler) for h in logging.getLogger().handlers)
    release_log_file()
    assert not any(isinstance(h, logging.FileHandler) for h in logging.getLogger().handlers)
    log.unlink()  # raises PermissionError on Windows if the handler were still open
    assert not log.exists()
    get_logger("test").warning("stderr logging still works")
