"""The doctor check registry: every diagnostic is a declared ``Check``.

A check has a name, a category, a ``run`` returning ok / warn / fail / skip
with a message, and an optional idempotent ``fix``. Every failing line carries
its next step — a diagnostic without a fix is a complaint. Network checks are
capped at five seconds and skipped under ``--offline``. No fix ever creates,
changes or deletes a secret.

0005's ``sobres deploy check`` and the container health check run these same
checks rather than their own, so there is one definition of "this install works".
"""

from __future__ import annotations

import importlib.util
import shlex
import shutil
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any, Literal

import httpx

from sobres.__about__ import __version__
from sobres.config import (
    config_path,
    ensure_secret_mode,
    has_secret_mode,
    legacy_dirs,
    user_config_dir,
)
from sobres.core.errors import SobresError
from sobres.data import massive as massive_probe
from sobres.data.providers import PROVIDERS
from sobres.data.storage.base import url_scheme
from sobres.settings import (
    ALPACA_ENVIRONMENT,
    ALPACA_KEY_ID,
    ALPACA_SECRET_KEY,
    RETIRED_SETTINGS,
    Setting,
    all_settings,
    get_setting,
)

Status = Literal["ok", "warn", "fail", "skip"]
NETWORK_TIMEOUT_S = 5.0
PYPI_URL = "https://pypi.org/pypi/sobres/json"
MIN_PYTHON = (3, 11)
MIN_FREE_BYTES = 200 * 1024 * 1024
EXTRAS: dict[str, tuple[str, ...]] = {
    "data": ("pandas_datareader",),
    "econ": ("statsmodels", "arch"),
    "opt": ("cvxpy",),
    "otel": ("opentelemetry.sdk",),
    "web": ("fastapi", "uvicorn"),
    "backtest": ("optuna",),
}


@dataclass(frozen=True)
class CheckResult:
    status: Status
    message: str
    fix_hint: str | None = None
    """The exact command or action that fixes it. Required when status is fail."""
    detail: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.status == "fail" and not self.fix_hint:
            raise ValueError(f"a failing check must carry a next step: {self.message!r}")


@dataclass(frozen=True)
class Check:
    name: str
    category: str
    run: Callable[[Any], CheckResult]
    fix: Callable[[Any], str | None] | None = None
    """Idempotent repair returning what it did, or None when not applicable."""
    network: bool = False
    touches_secret: bool = False  # always False: fixes never write secrets


@dataclass(frozen=True)
class CheckReport:
    name: str
    category: str
    status: Status
    message: str
    fix_hint: str | None
    fixed: str | None = None
    detail: dict[str, Any] = field(default_factory=dict)


_CHECKS: list[Check] = []


def declare_check(check: Check) -> Check:
    if any(c.name == check.name for c in _CHECKS):
        raise ValueError(f"check {check.name!r} declared twice")
    _CHECKS.append(check)
    return check


def all_checks() -> list[Check]:
    return list(_CHECKS)


def run_checks(
    ctx: Any,
    *,
    offline: bool = False,
    fix: bool = False,
    only: Sequence[str] | None = None,
) -> list[CheckReport]:
    reports: list[CheckReport] = []
    for check in _CHECKS:
        if only is not None and check.name not in only:
            continue
        if check.network and offline:
            reports.append(
                CheckReport(check.name, check.category, "skip", "skipped (offline)", None)
            )
            continue
        fixed: str | None = None
        try:
            result = check.run(ctx)
            if fix and result.status in ("warn", "fail") and check.fix is not None:
                fixed = check.fix(ctx)
                if fixed is not None:
                    result = check.run(ctx)
        except SobresError as exc:
            result = CheckResult("fail", exc.message, exc.hint or "see the message above")
        except Exception as exc:
            result = CheckResult(
                "fail", f"{type(exc).__name__}: {exc}", "rerun with --debug and report the error"
            )
        reports.append(
            CheckReport(
                check.name,
                check.category,
                result.status,
                result.message,
                result.fix_hint,
                fixed,
                dict(result.detail),
            )
        )
    return reports


def exit_code(reports: Sequence[CheckReport], *, strict: bool = False) -> int:
    if any(r.status == "fail" for r in reports):
        return 1
    if strict and any(r.status == "warn" for r in reports):
        return 1
    return 0


# --------------------------------------------------------------------------- #
# Network helper
# --------------------------------------------------------------------------- #


def _probe(url: str, timeout: float = NETWORK_TIMEOUT_S) -> tuple[bool, str]:
    try:
        response = httpx.get(url, timeout=timeout, follow_redirects=True)
    except httpx.HTTPError as exc:
        return False, f"unreachable ({type(exc).__name__})"
    if response.status_code >= 500:
        return False, f"HTTP {response.status_code}"
    return True, f"HTTP {response.status_code}"


# --------------------------------------------------------------------------- #
# 0001 checks
# --------------------------------------------------------------------------- #


def _python_version(ctx: Any) -> CheckResult:
    version = sys.version_info[:3]
    text = ".".join(str(v) for v in version)
    if version[:2] < MIN_PYTHON:
        return CheckResult(
            "fail",
            f"Python {text} is below the minimum {'.'.join(map(str, MIN_PYTHON))}",
            "install Python 3.11 or newer and reinstall sobres",
        )
    return CheckResult("ok", f"Python {text}")


declare_check(Check("python-version", "runtime", _python_version))


def _installed_version(ctx: Any) -> CheckResult:
    return CheckResult("ok", f"sobres {__version__}")


declare_check(Check("sobres-version", "runtime", _installed_version))


def latest_release(timeout: float = NETWORK_TIMEOUT_S) -> str | None:
    """The newest version on PyPI, or None when unknown. Never raises."""
    try:
        response = httpx.get(PYPI_URL, timeout=timeout)
    except httpx.HTTPError:
        return None
    if response.status_code != 200:
        return None
    try:
        return str(response.json()["info"]["version"])
    except (KeyError, ValueError, TypeError):
        return None


def _newer_release(ctx: Any) -> CheckResult:
    latest = latest_release()
    if latest is None:
        return CheckResult("skip", "could not query PyPI for a newer release")
    if _version_tuple(latest) > _version_tuple(__version__):
        return CheckResult(
            "warn", f"sobres {latest} is available (installed {__version__})", "run: sobres upgrade"
        )
    return CheckResult("ok", f"up to date (latest on PyPI: {latest})")


def _version_tuple(text: str) -> tuple[int, ...]:
    parts: list[int] = []
    for piece in text.split("."):
        digits = "".join(ch for ch in piece if ch.isdigit())
        parts.append(int(digits) if digits else 0)
    return tuple(parts)


declare_check(Check("newer-release", "runtime", _newer_release, network=True))


def detect_installer(environ: dict[str, str] | None = None) -> str:
    """pip, pipx, uv or container — detected, not assumed."""
    env = environ if environ is not None else {}
    if (
        env.get("SOBRES_CONTAINER", "").strip().lower() in ("1", "true", "yes")
        or Path("/.dockerenv").exists()
    ):
        return "container"
    prefix = str(sys.prefix).lower()
    if "pipx" in prefix:
        return "pipx"
    if "/uv/" in prefix or "uv/tools" in prefix or env.get("UV_TOOL_DIR"):
        return "uv"
    return "pip"


# argv lists, never a string split on spaces: the interpreter path may contain one
# (a virtualenv under "My Drive", "Program Files").
UPGRADE_ARGV: dict[str, list[str]] = {
    "pip": [sys.executable, "-m", "pip", "install", "--upgrade", "sobres"],
    "pipx": ["pipx", "upgrade", "sobres"],
    "uv": ["uv", "tool", "upgrade", "sobres"],
    "container": ["docker", "pull", "aisolutionslab/sobres:latest"],
}
UNINSTALL_ARGV: dict[str, list[str]] = {
    "pip": [sys.executable, "-m", "pip", "uninstall", "-y", "sobres"],
    "pipx": ["pipx", "uninstall", "sobres"],
    "uv": ["uv", "tool", "uninstall", "sobres"],
}
UPGRADE_COMMANDS: dict[str, str] = {k: shlex.join(v) for k, v in UPGRADE_ARGV.items()}
UNINSTALL_COMMANDS: dict[str, str] = {k: shlex.join(v) for k, v in UNINSTALL_ARGV.items()}


def _installer(ctx: Any) -> CheckResult:
    name = detect_installer(dict(ctx.environ))
    return CheckResult("ok", f"installed with {name}", detail={"installer": name})


declare_check(Check("installer", "runtime", _installer))


def _config_file(ctx: Any) -> CheckResult:
    path = ctx.config.path
    if not path.exists():
        return CheckResult(
            "warn",
            f"no config file at {path}",
            "run: sobres init  (the tool works without one on keyless providers)",
        )
    if ctx.config.error is not None:
        exc = ctx.config.error
        return CheckResult("fail", exc.message, exc.hint or "run: sobres init")
    if not has_secret_mode(path):
        return CheckResult(
            "fail", f"{path} is not mode 0600", f"run: chmod 600 {path}  (or: sobres doctor --fix)"
        )
    return CheckResult("ok", f"config file {path} (mode 0600)")


def _fix_config_file(ctx: Any) -> str | None:
    path = ctx.config.path
    if not path.exists():
        user_config_dir().mkdir(parents=True, exist_ok=True)
        return None  # creating the file itself would mean writing settings; not ours to do
    return "set mode 0600" if ensure_secret_mode(path) else None


declare_check(Check("config-file", "configuration", _config_file, fix=_fix_config_file))


def set_hint(setting: Setting, placeholder: str = "<value>") -> str:
    """How to supply a setting. A secret is typed at a hidden prompt, not into shell history."""
    command = f"sobres config set {setting.key} {placeholder}"
    if setting.secret and not setting.advanced:
        return f"run: sobres doctor --keys  (asked without echo; or: {command})"
    return f"run: {command}"


def _setting_check(setting: Setting) -> Callable[[Any], CheckResult]:
    def run(ctx: Any) -> CheckResult:
        value = ctx.config.get(setting.key)
        source = ctx.config.source(setting.key)
        if value in (None, "") and setting.required:
            return CheckResult(
                "fail",
                f"{setting.key} is required and not set",
                set_hint(setting) + (f"  (obtain: {setting.obtain})" if setting.obtain else ""),
            )
        if value in (None, ""):
            affected = f"; without it: {', '.join(setting.affects)}" if setting.affects else ""
            return CheckResult(
                "ok" if not setting.affects else "warn",
                f"{setting.key} not set{affected}",
                set_hint(setting) if setting.affects else None,
            )
        shown = "present" if setting.secret else str(value)
        return CheckResult("ok", f"{setting.key}: {shown} (from {source})")

    return run


for _setting in all_settings():
    declare_check(Check(f"setting:{_setting.key}", "settings", _setting_check(_setting)))


def _options_config(ctx: Any) -> CheckResult:
    """The options research settings: a parseable study start, a positive budget, a key."""
    start = ctx.config.get("options_study_start")
    if start not in (None, ""):
        try:
            date.fromisoformat(str(start))
        except ValueError:
            return CheckResult(
                "fail",
                f"options_study_start {start!r} is not a YYYY-MM-DD date",
                "run: sobres config set options_study_start 2021-01-04",
            )
    budget = ctx.config.get("options_request_budget")
    if budget not in (None, "") and int(budget) < 1:
        return CheckResult(
            "fail",
            f"options_request_budget must be at least 1; got {budget}",
            "run: sobres config set options_request_budget 50000",
        )
    if ctx.config.get("massive_api_key") in (None, ""):
        return CheckResult(
            "ok",
            "options settings are valid; massive_api_key is not set, so live options "
            "reads are unavailable",
        )
    return CheckResult("ok", "options settings are valid")


declare_check(Check("options-config", "settings", _options_config))


def _retry_policy(ctx: Any) -> CheckResult:
    """Provider retry settings in range, and the backoff schedule they produce (0022)."""
    from sobres.data.ratelimit import RetryPolicy

    attempts = int(ctx.config.get("provider_retry_attempts"))
    interval = int(ctx.config.get("yfinance_min_interval_ms"))
    if not 1 <= attempts <= 10:
        return CheckResult(
            "fail",
            f"provider_retry_attempts must be 1 to 10; got {attempts}",
            "run: sobres config set provider_retry_attempts 5",
        )
    if not 0 <= interval <= 10000:
        return CheckResult(
            "fail",
            f"yfinance_min_interval_ms must be 0 to 10000; got {interval}",
            "run: sobres config set yfinance_min_interval_ms 500",
        )
    policy = RetryPolicy(attempts=attempts)
    waits = ", ".join(f"{w:g}s" for w in policy.schedule()) or "none"
    return CheckResult(
        "ok",
        f"{attempts} attempts, waits {waits} (cap {policy.cap_s:g}s); "
        f"yfinance paced at {interval} ms",
    )


declare_check(Check("retry-policy", "settings", _retry_policy))


def _setting_live_check(setting: Setting) -> Callable[[Any], CheckResult]:
    def run(ctx: Any) -> CheckResult:
        value = ctx.config.get(setting.key)
        if value in (None, ""):
            return CheckResult("skip", f"{setting.key} not set; nothing to verify")
        assert setting.validate_live is not None
        outcome = setting.validate_live(str(value))
        if outcome.ok:
            return CheckResult("ok", f"{setting.key}: {outcome.message}")
        return CheckResult(
            "fail",
            f"{setting.key}: {outcome.message}",
            f"{set_hint(setting, '<KEY>')}  (obtain: {setting.obtain})",
        )

    return run


for _setting in all_settings():
    if _setting.validate_live is not None:
        declare_check(
            Check(
                f"setting-live:{_setting.key}",
                "settings",
                _setting_live_check(_setting),
                network=True,
            )
        )


def _massive_entitlements(ctx: Any) -> CheckResult:
    """Authentication is not entitlement: name each dataset the key can and cannot read."""
    key = ctx.config.get("massive_api_key")
    if key in (None, ""):
        return CheckResult("skip", "massive_api_key not set; entitlements not checked")
    outcomes = massive_probe.probe_entitlements(str(key))
    denied = [o.message for o in outcomes if not o.ok]
    if not denied:
        return CheckResult("ok", "massive entitlements: " + "; ".join(o.message for o in outcomes))
    return CheckResult(
        "warn",
        "massive entitlements: " + "; ".join(denied),
        "options quotes need Options Advanced and earnings need the Benzinga add-on: "
        "https://massive.com/pricing?product=options",
    )


declare_check(
    Check("setting-live:massive_entitlements", "settings", _massive_entitlements, network=True)
)


def _alpaca_credentials(ctx: Any) -> CheckResult:
    """The key id and secret only prove anything together: one ``GET /v2/account``."""
    key_id = ctx.config.get(ALPACA_KEY_ID.key)
    secret = ctx.config.get(ALPACA_SECRET_KEY.key)
    missing = [s.key for s, v in ((ALPACA_KEY_ID, key_id), (ALPACA_SECRET_KEY, secret)) if not v]
    if missing:
        return CheckResult("skip", f"{' and '.join(missing)} not set; the pair is not verified")
    environment = str(ctx.config.get(ALPACA_ENVIRONMENT.key) or "paper")
    outcome = ctx.verify_broker_credentials(str(key_id), str(secret), environment)
    if outcome.ok:
        return CheckResult("ok", outcome.message)
    return CheckResult(
        "fail",
        outcome.message,
        f"re-enter the pair: sobres doctor --keys  (obtain: {ALPACA_KEY_ID.obtain})",
    )


declare_check(
    Check("setting-live:alpaca_credentials", "settings", _alpaca_credentials, network=True)
)


def _retired_settings(ctx: Any) -> CheckResult:
    """A config file from an older version may carry settings a release removed (0021)."""
    retired = ctx.config.retired_keys
    if not retired:
        return CheckResult("ok", "no retired settings in the config file")
    named = ", ".join(f"{key} (removed in {RETIRED_SETTINGS[key]})" for key in retired)
    return CheckResult(
        "warn",
        f"the config file carries retired settings, now ignored: {named}",
        "run: " + " && ".join(f"sobres config unset {key}" for key in retired),
        detail={"retired": retired},
    )


declare_check(Check("retired-settings", "configuration", _retired_settings))


def _auth(ctx: Any) -> CheckResult:
    """How the web UI signs people in: the deployment token."""
    return CheckResult(
        "ok",
        "token: the deployment token `sobres serve` prints (loopback needs none)",
        detail={"backend": "token"},
    )


declare_check(Check("auth", "configuration", _auth))


def _db_url(ctx: Any) -> CheckResult:
    url = ctx.config.db_url
    scheme = url_scheme(url)
    from sobres.data.storage.base import registered_backends, removed_backend_error

    removed = removed_backend_error(scheme)
    if removed is not None:
        return CheckResult("fail", removed.message, removed.hint)
    if scheme not in registered_backends():
        return CheckResult(
            "fail",
            f"no backend for scheme {scheme!r}",
            f"set SOBRES_DB_URL to one of: {', '.join(registered_backends())}",
        )
    return CheckResult("ok", f"backend {scheme}", detail={"url_scheme": scheme})


declare_check(Check("db-url", "storage", _db_url))


def _db_reachable(ctx: Any) -> CheckResult:
    storage = ctx.storage
    if not storage.integrity_check():
        return CheckResult(
            "fail",
            f"database {storage.location} failed its integrity check",
            "run: sobres db repair",
        )
    probe_key = "__doctor_probe__"
    storage.kv.set(probe_key, datetime.now(UTC).isoformat())
    storage.kv.delete(probe_key)
    return CheckResult("ok", f"database {storage.location} readable and writable")


declare_check(Check("db-reachable", "storage", _db_reachable))


def _db_schema(ctx: Any) -> CheckResult:
    storage = ctx.storage
    pending = storage.pending_migrations()
    if pending:
        return CheckResult(
            "fail",
            f"{len(pending)} pending migration(s): {', '.join(pending)}",
            "run: sobres doctor --fix  (or any command; migrations apply on open)",
        )
    return CheckResult("ok", f"schema version {storage.schema_version()} matches the code")


def _fix_db_schema(ctx: Any) -> str | None:
    applied = ctx.storage.migrate()
    return f"applied {', '.join(applied)}" if applied else None


declare_check(Check("db-schema", "storage", _db_schema, fix=_fix_db_schema))


def _cache(ctx: Any) -> CheckResult:
    stats = ctx.storage.observations.cache_stats()
    if stats.entries == 0:
        return CheckResult("ok", "cache is empty")
    age = ""
    if stats.oldest_fetch is not None:
        days = (datetime.now(UTC) - stats.oldest_fetch).days
        age = f", oldest fetch {days}d ago"
    return CheckResult(
        "ok",
        f"{stats.entries:,} observations in {stats.series} series, "
        f"{stats.size_bytes / 1e6:.1f} MB on disk{age}",
    )


declare_check(Check("cache", "storage", _cache))


def _disk_space(ctx: Any) -> CheckResult:
    storage = ctx.storage
    location = Path(storage.location) if storage.location != ":memory:" else Path.cwd()
    probe = location if location.exists() else location.parent
    try:
        usage = shutil.disk_usage(probe)
    except OSError:
        return CheckResult("skip", "could not determine free disk space")
    free_mb = usage.free / 1e6
    if usage.free < MIN_FREE_BYTES:
        return CheckResult(
            "warn", f"only {free_mb:.0f} MB free at {probe}", "free disk space or move the database"
        )
    return CheckResult("ok", f"{free_mb / 1000:.1f} GB free at {probe}")


declare_check(Check("disk-space", "storage", _disk_space))


def _provider_check(spec: Any) -> Callable[[Any], CheckResult]:
    def run(ctx: Any) -> CheckResult:
        if spec.requires_setting:
            value = ctx.config.get(spec.requires_setting)
            if value in (None, ""):
                return CheckResult(
                    "skip", f"{spec.name}: {spec.requires_setting} not set; reachability not probed"
                )
        ok, text = _probe(spec.reachability_url)
        if not ok:
            return CheckResult(
                "warn", f"{spec.name} {text}", "check your network or proxy; retry later"
            )
        return CheckResult("ok", f"{spec.name} reachable ({text})")

    return run


for _spec in PROVIDERS:
    declare_check(
        Check(f"provider:{_spec.name}", "providers", _provider_check(_spec), network=True)
    )


YFINANCE_DIVIDENDS_URL = (
    "https://query2.finance.yahoo.com/v8/finance/chart/MSFT?range=1y&interval=3mo&events=div"
)


def _yfinance_dividends(ctx: Any) -> CheckResult:
    """The ex-dividend read ``options scan-report`` needs (0028); keyless, like prices."""
    ok, text = _probe(YFINANCE_DIVIDENDS_URL)
    if not ok:
        return CheckResult(
            "warn",
            f"yfinance dividends {text}",
            "check your network or proxy; until it answers, options scan-report marks "
            "names Dividend Data Unavailable",
        )
    return CheckResult("ok", f"yfinance dividends reachable ({text})")


declare_check(Check("provider:yfinance-dividends", "providers", _yfinance_dividends, network=True))


def _module_present(name: str) -> bool:
    """``find_spec`` raises when a dotted name's parent package is absent; absent is absent."""
    try:
        return importlib.util.find_spec(name) is not None
    except ModuleNotFoundError:
        return False


def _extras(ctx: Any) -> CheckResult:
    if not _module_present("yfinance"):
        return CheckResult(
            "fail",
            "required price client yfinance is missing",
            "run: pip install --upgrade sobres",
        )
    installed = [
        name for name, modules in EXTRAS.items() if all(_module_present(m) for m in modules)
    ]
    missing = [name for name in EXTRAS if name not in installed]
    text = f"installed extras: {', '.join(installed) or 'none'}"
    if missing:
        return CheckResult("ok", text + f" (available: {', '.join(missing)})")
    return CheckResult("ok", text)


declare_check(Check("extras", "runtime", _extras))


def _excel_templates(ctx: Any) -> CheckResult:
    """The two workbooks ``options scan-report`` and ``options position tracker`` fill (0029)."""
    fix = "run: pip install --force-reinstall sobres"
    try:
        from sobres.cli.excel import check_templates
    except ImportError as exc:
        return CheckResult("fail", f"excel templates: openpyxl is missing ({exc})", fix)
    problems = check_templates()
    if problems:
        return CheckResult("fail", "excel templates: " + "; ".join(problems), fix)
    return CheckResult("ok", "excel templates: Options Scanner and Position Tracker open")


declare_check(Check("excel-templates", "runtime", _excel_templates))


def _today() -> date:
    return date.today()


def _nyse_nasdaq_snapshot(ctx: Any) -> CheckResult:
    """Age of the bundled ``nyse-nasdaq`` universe (0031 MX1): warn past 90 days."""
    from sobres.data.indexes import NYSE_NASDAQ, SNAPSHOT_MAX_AGE_DAYS, load_index

    snap = load_index(NYSE_NASDAQ)
    assert snap is not None
    age = (_today() - snap.as_of).days
    message = (
        f"nyse-nasdaq snapshot: {len(snap.tickers)} names as of {snap.as_of.isoformat()} "
        f"({age} days old)"
    )
    if age > SNAPSHOT_MAX_AGE_DAYS:
        return CheckResult(
            "warn",
            message + f", older than {SNAPSHOT_MAX_AGE_DAYS} days",
            "refresh it from a checkout: python scripts/refresh_index_constituents.py "
            "--only nyse-nasdaq (or upgrade: pip install --upgrade sobres)",
        )
    return CheckResult("ok", message)


declare_check(Check("nyse-nasdaq-snapshot", "runtime", _nyse_nasdaq_snapshot))


def _legacy_dirs(ctx: Any) -> CheckResult:
    found = [p for p in legacy_dirs() if p.exists()]
    if not found:
        return CheckResult("ok", "no legacy config or data directories")
    moves = "; ".join(
        f"mv {p} {user_config_dir() if 'config' in str(p) else user_config_dir().parent / 'sobres'}"
        for p in found
    )
    return CheckResult(
        "warn",
        f"legacy directory found: {', '.join(str(p) for p in found)}",
        f"move it yourself if you want the old data: {moves}",
    )


declare_check(Check("legacy-directories", "configuration", _legacy_dirs))


def check_for(name: str) -> Check:
    for check in _CHECKS:
        if check.name == name:
            return check
    raise KeyError(name)


def config_path_for(ctx: Any) -> Path:
    return config_path(ctx.environ)


def setting_for(key: str) -> Setting:
    return get_setting(key)


# The deployment checks (0005) live beside the deployment knowledge; importing
# them here is what registers them, so `sobres doctor` in the container reports
# the data mount and the user it runs as.
from sobres import deploy as _deploy  # noqa: E402

__all__ = ["Check", "CheckReport", "CheckResult", "all_checks", "declare_check", "run_checks"]
_ = _deploy
