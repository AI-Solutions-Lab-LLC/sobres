"""The settings registry: every configurable value is one declaration here.

From one ``Setting`` the tool derives ``sobres init`` (prompt), ``sobres doctor``
(check), ``sobres config set|show`` (accept, mask) and — from 0004 — the settings
page. Nothing else may read ``os.environ``: ``tests/cli/test_settings.py``
scans the source tree and fails on an env var that is not declared here.

Two naming rules are tested:

* every declared env var starts with ``SOBRES_`` (0011), except a setting marked
  ``standard=True`` — a third-party convention such as the OpenTelemetry
  ``OTEL_*`` names that must keep their published spelling to work at all;
* any variable carrying the pre-rename prefix aborts startup naming the
  replacement (0011, "Old names fail loudly, never silently").
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any, Literal

from sobres.core.errors import ConfigurationError

ENV_PREFIX = "SOBRES_"
# Built from pieces so the repository-wide "no residual old name" test stays
# meaningful: this is the one place the old prefix must be spelled.
LEGACY_ENV_PREFIX = "".join(("QUANT", "FOLIO", "_"))

SettingType = Literal["str", "int", "float", "bool", "path"]
LiveValidator = Callable[[str], "LiveResult"]


@dataclass(frozen=True)
class LiveResult:
    """Outcome of a setting's one-request live validation."""

    ok: bool
    message: str


@dataclass
class Setting:
    """One configurable value, declared once."""

    key: str
    env: str
    description: str
    type: SettingType = "str"
    default: Any = None
    required: bool = False
    secret: bool = False
    obtain: str | None = None
    affects: tuple[str, ...] = ()
    """Commands that will not work without this setting (named in prompts)."""
    validate_live: LiveValidator | None = field(default=None, compare=False)
    standard: bool = False
    """True for an externally standardized env name exempt from the prefix rule."""
    aliases: tuple[str, ...] = ()
    """Additional env names accepted for this setting (lower precedence)."""
    choices: tuple[str, ...] = ()
    advanced: bool = False
    """Not asked by `sobres init` unless --advanced; still settable everywhere else."""
    pitch: str | None = None
    """What supplying this value gets the user, printed by `sobres init` above the prompt."""
    browser_editable: bool = True
    """False for settings the web UI must not change (where data lives, where traces go,
    which file is the config); ``PUT /api/v1/settings`` refuses them. The CLI is unaffected."""

    @property
    def env_names(self) -> tuple[str, ...]:
        return (self.env, *self.aliases)

    def coerce(self, raw: str | Any) -> Any:
        """Parse a string from env or file into the declared type."""
        if raw is None:
            return None
        if self.type == "str" or self.type == "path":
            value = str(raw)
            if self.choices and value not in self.choices:
                raise ConfigurationError(
                    f"{self.key} must be one of {', '.join(self.choices)}; got {value!r}",
                    hint=f"run: sobres config set {self.key} <value>",
                )
            return value
        if self.type == "int":
            try:
                return int(raw)
            except (TypeError, ValueError) as exc:
                raise ConfigurationError(
                    f"{self.key} must be an integer; got {raw!r}",
                    hint=f"run: sobres config set {self.key} <integer>",
                ) from exc
        if self.type == "float":
            try:
                return float(raw)
            except (TypeError, ValueError) as exc:
                raise ConfigurationError(
                    f"{self.key} must be a number; got {raw!r}",
                    hint=f"run: sobres config set {self.key} <number>",
                ) from exc
        if isinstance(raw, bool):
            return raw
        text = str(raw).strip().lower()
        if text in {"1", "true", "yes", "on"}:
            return True
        if text in {"0", "false", "no", "off"}:
            return False
        raise ConfigurationError(
            f"{self.key} must be true or false; got {raw!r}",
            hint=f"run: sobres config set {self.key} true",
        )


_REGISTRY: dict[str, Setting] = {}


def declare(setting: Setting) -> Setting:
    """Register a setting. Keys and env names are unique across the registry."""
    if setting.key in _REGISTRY:
        raise ValueError(f"setting {setting.key!r} declared twice")
    for existing in _REGISTRY.values():
        if set(existing.env_names) & set(setting.env_names):
            raise ValueError(f"env name of {setting.key!r} clashes with {existing.key!r}")
    _REGISTRY[setting.key] = setting
    return setting


def all_settings() -> list[Setting]:
    """Every declared setting, in declaration order (the order ``init`` walks)."""
    return list(_REGISTRY.values())


def get_setting(key: str) -> Setting:
    try:
        return _REGISTRY[key]
    except KeyError:
        known = ", ".join(sorted(_REGISTRY))
        raise ConfigurationError(
            f"unknown setting {key!r}", hint=f"known settings: {known}"
        ) from None


# Settings a release removed, with the version that removed them. A config file written
# by an older version may still carry one: resolution skips it, `sobres doctor` names it
# with the fix, and `sobres config unset` accepts it. Its environment variable is read by
# nothing, so it is ignored.
RETIRED_SETTINGS: dict[str, str] = {
    "gcp_project": "2.0.0",
    "gcp_region": "2.0.0",
    "secrets_backend": "2.0.0",
    "cloud_env": "2.0.0",
    "auth_backend": "2.0.0",
    "auth_allowlist": "2.0.0",
    "firebase_web_key": "2.0.0",
    "session_signing_key": "2.0.0",
}


def retired_setting(key: str) -> str | None:
    """The version that removed ``key``, or None when it was never retired."""
    return RETIRED_SETTINGS.get(key)


def is_secret_key(key: str) -> bool:
    """The masking rule from the cli-shell spec: key/token/secret in the name."""
    lowered = key.lower()
    return any(marker in lowered for marker in ("key", "token", "secret", "password"))


def check_legacy_environment(environ: Mapping[str, str]) -> None:
    """Refuse to start while any pre-rename variable is set (0011).

    A stale variable would otherwise read as unset and the tool would silently
    use a default — the failure mode the rename must not introduce.
    """
    stale = sorted(name for name in environ if name.startswith(LEGACY_ENV_PREFIX))
    if not stale:
        return
    renamed = [f"{name} → {ENV_PREFIX}{name[len(LEGACY_ENV_PREFIX) :]}" for name in stale]
    raise ConfigurationError(
        "the environment still carries variables from the project's former name: "
        + ", ".join(stale),
        hint="rename them and retry: " + "; ".join(renamed),
    )


# --------------------------------------------------------------------------- #
# Declarations. Order matters: it is the order ``sobres init`` walks.
# --------------------------------------------------------------------------- #


def _validate_fred_key(value: str) -> LiveResult:
    # Imported lazily so the settings registry never depends on the data layer.
    from sobres.data.fred_provider import validate_api_key

    return validate_api_key(value)


FRED_API_KEY = declare(
    Setting(
        key="fred_api_key",
        env="SOBRES_FRED_API_KEY",
        aliases=("FRED_API_KEY",),
        description="Unlocks FRED macro series and the live risk-free rate.",
        pitch=(
            "Free, and the one key every analysis benefits from: 800,000+ Federal Reserve "
            "series (rates, inflation, employment, GDP) and the live 3-month T-bill rate "
            "behind every Sharpe ratio, instead of a stale fallback."
        ),
        secret=True,
        required=False,
        obtain=(
            "https://fredaccount.stlouisfed.org/apikeys  (free: create an account, then "
            "Request API Key)"
        ),
        affects=("data.macro",),
        validate_live=_validate_fred_key,
    )
)


def _validate_alpaca(value: str) -> LiveResult:
    # A key id alone cannot be checked; the pair is verified once the secret is known, by
    # the wizard and by the `setting-live:alpaca_credentials` doctor line.
    return LiveResult(bool(value.strip()), "key id recorded; the pair is checked with the secret")


ALPACA_KEY_ID = declare(
    Setting(
        key="alpaca_key_id",
        browser_editable=False,
        env="SOBRES_ALPACA_KEY_ID",
        description="Alpaca API key id (paper or live; they differ). Enables `sobres trade`.",
        pitch=(
            "Turns sobres from analysis into action: preview, place and track the orders your "
            "optimized portfolio calls for, with positions and fills reconciled. Starts on a "
            "free paper account with simulated money, so you can trade the plan before any "
            "real dollar moves."
        ),
        secret=True,
        obtain=(
            "https://app.alpaca.markets/signup  (free), then "
            "https://app.alpaca.markets/paper/dashboard/overview  -> API Keys -> Generate"
        ),
        affects=("trade.preview",),
        validate_live=_validate_alpaca,
    )
)

ALPACA_SECRET_KEY = declare(
    Setting(
        key="alpaca_secret_key",
        browser_editable=False,
        env="SOBRES_ALPACA_SECRET_KEY",
        description="Alpaca API secret key matching the key id.",
        pitch=(
            "The other half of the pair: with both, `sobres trade` can act on your account. "
            "Typed without echo, stored only in the 0600 config file, and never printed."
        ),
        secret=True,
        obtain=(
            "shown once, next to the key id, when you Generate it at "
            "https://app.alpaca.markets/paper/dashboard/overview"
        ),
        affects=("trade.preview",),
    )
)

ALPACA_ENVIRONMENT = declare(
    Setting(
        key="alpaca_environment",
        env="SOBRES_ALPACA_ENVIRONMENT",
        description="Which Alpaca account the credentials address: paper (default) or live.",
        default="paper",
        choices=("paper", "live"),
    )
)


def _validate_massive_key(value: str) -> LiveResult:
    # Imported lazily so the settings registry never depends on the data layer.
    from sobres.data.massive import validate_api_key

    return validate_api_key(value)


MASSIVE_API_KEY = declare(
    Setting(
        key="massive_api_key",
        env="SOBRES_MASSIVE_API_KEY",
        description=(
            "Massive (formerly Polygon.io) market-data API key: stocks, options contracts "
            "and quotes."
        ),
        pitch=(
            "Exchange-grade US market data, including the options contracts and quotes the "
            "pre-earnings options research (0018) is being built on. That work is in "
            "progress; add the key now and it is verified and ready when it lands. The free "
            "plan gives every US ticker, end-of-day bars and 2 years of history at 5 calls a "
            "minute; paid plans add options data and up to 20+ years."
        ),
        secret=True,
        obtain=(
            "https://massive.com/dashboard/signup  (free tier available), then "
            "https://massive.com/dashboard/keys"
        ),
        validate_live=_validate_massive_key,
    )
)

OPTIONS_PROVIDER = declare(
    Setting(
        key="options_provider",
        advanced=True,
        env="SOBRES_OPTIONS_PROVIDER",
        description="Options data adapter for the pre-earnings research (0018).",
        default="massive",
        choices=("massive",),
    )
)

EARNINGS_PROVIDER = declare(
    Setting(
        key="earnings_provider",
        advanced=True,
        env="SOBRES_EARNINGS_PROVIDER",
        description="Earnings calendar adapter for the pre-earnings research (0018).",
        default="massive-benzinga",
        choices=("massive-benzinga",),
    )
)

OPTIONS_STUDY_START = declare(
    Setting(
        key="options_study_start",
        advanced=True,
        env="SOBRES_OPTIONS_STUDY_START",
        description=(
            "First session (YYYY-MM-DD) of the options backfill and backtest window. "
            "Unset means the adapter's earliest entitled date."
        ),
        default=None,
    )
)

OPTIONS_REQUEST_BUDGET = declare(
    Setting(
        key="options_request_budget",
        advanced=True,
        env="SOBRES_OPTIONS_REQUEST_BUDGET",
        description=(
            "Most provider requests one options run may spend. A run that reaches it stops "
            "at a checkpoint and reports what it covered. Unset means unbounded."
        ),
        type="int",
        default=None,
    )
)

PROVIDER_RETRY_ATTEMPTS = declare(
    Setting(
        key="provider_retry_attempts",
        advanced=True,
        env="SOBRES_PROVIDER_RETRY_ATTEMPTS",
        description=(
            "Tries per provider request before giving up on a rate limit or outage. Default 5."
        ),
        type="int",
        default=5,
    )
)

YFINANCE_MIN_INTERVAL_MS = declare(
    Setting(
        key="yfinance_min_interval_ms",
        advanced=True,
        env="SOBRES_YFINANCE_MIN_INTERVAL_MS",
        description=(
            "Minimum gap between Yahoo Finance calls, in milliseconds. Default 500. "
            "Raise it if you see 429s."
        ),
        type="int",
        default=500,
    )
)

TRADING_LIVE_ENABLED = declare(
    Setting(
        key="trading_live_enabled",
        advanced=True,
        env="SOBRES_TRADING_LIVE_ENABLED",
        description="Must be true before any command may address a live brokerage account.",
        type="bool",
        default=False,
    )
)


DB_URL = declare(
    Setting(
        key="db_url",
        advanced=True,
        browser_editable=False,
        env="SOBRES_DB_URL",
        description=(
            "Storage backend URL. Defaults to SQLite in the user data directory; "
            "0005 sets sqlite:////data/sobres.db in the container."
        ),
        type="str",
        default=None,
        secret=True,  # a database URL may carry credentials; redact it everywhere
        obtain="leave empty for the default SQLite file",
    )
)

LOG_LEVEL = declare(
    Setting(
        key="log_level",
        advanced=True,
        env="SOBRES_LOG_LEVEL",
        description="Default log level for stderr (DEBUG, INFO, WARNING, ERROR).",
        default="WARNING",
        choices=("DEBUG", "INFO", "WARNING", "ERROR"),
    )
)

LOG_FORMAT = declare(
    Setting(
        key="log_format",
        advanced=True,
        env="SOBRES_LOG_FORMAT",
        description="Log rendering: 'auto' (human on a TTY, JSON otherwise), 'human' or 'json'.",
        default="auto",
        choices=("auto", "human", "json"),
    )
)

LOG_FILE = declare(
    Setting(
        key="log_file",
        advanced=True,
        env="SOBRES_LOG_FILE",
        description="Optional JSON log file, rotated at 10 MB with 5 backups kept.",
        type="path",
        default=None,
    )
)

IMPLAUSIBLE_MOVE = declare(
    Setting(
        key="implausible_move_threshold",
        advanced=True,
        env="SOBRES_IMPLAUSIBLE_MOVE_THRESHOLD",
        description="Single-day return above which an observation is flagged (default 50%).",
        type="float",
        default=0.5,
    )
)

SLOW_QUERY_MS = declare(
    Setting(
        key="slow_query_ms",
        advanced=True,
        env="SOBRES_SLOW_QUERY_MS",
        description="Storage operations slower than this many milliseconds log at WARNING.",
        type="int",
        default=500,
    )
)

CONFIG_FILE = declare(
    Setting(
        key="config_file",
        advanced=True,
        browser_editable=False,
        env="SOBRES_CONFIG_FILE",
        description=(
            "Override the config file location (default: <user-config-dir>/sobres/config.toml)."
        ),
        type="path",
        default=None,
    )
)

OTEL_ENDPOINT = declare(
    Setting(
        key="otel_exporter_otlp_endpoint",
        advanced=True,
        browser_editable=False,
        env="OTEL_EXPORTER_OTLP_ENDPOINT",
        description=(
            "OpenTelemetry collector endpoint. Setting it activates tracing "
            "(requires: pip install sobres[otel])."
        ),
        default=None,
        standard=True,
    )
)

OTEL_TRACES_EXPORTER = declare(
    Setting(
        key="otel_traces_exporter",
        advanced=True,
        browser_editable=False,
        env="OTEL_TRACES_EXPORTER",
        description="OpenTelemetry traces exporter name ('otlp', 'console' or 'none').",
        default=None,
        standard=True,
    )
)

FIXTURE_DIR = declare(
    Setting(
        key="fixture_dir",
        advanced=True,
        env="SOBRES_FIXTURE_DIR",
        description=(
            "Serve every provider from recorded payloads in this directory instead of "
            "the network (used by the test suite and CI's clean-install smoke test)."
        ),
        type="path",
        default=None,
    )
)

PPP_PROVIDER = declare(
    Setting(
        key="ppp_provider",
        advanced=True,
        env="SOBRES_PPP_PROVIDER",
        description="PPP conversion factors: worldbank (ICP PA.NUS.PPP, keyless) or oecd.",
        type="str",
        default="worldbank",
        choices=("worldbank", "oecd"),
    )
)

PPP_STALE_YEARS = declare(
    Setting(
        key="ppp_stale_years",
        advanced=True,
        env="SOBRES_PPP_STALE_YEARS",
        description="Flag a PPP figure whose benchmark year is older than this many years.",
        type="int",
        default=3,
    )
)

CONTAINER = declare(
    Setting(
        key="container",
        advanced=True,
        env="SOBRES_CONTAINER",
        description=(
            "Set to 1 by the container image so `sobres upgrade` knows how it was installed."
        ),
        type="bool",
        default=False,
    )
)
