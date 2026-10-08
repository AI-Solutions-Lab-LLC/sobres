"""The runtime context handed to every handler: config, storage, providers, I/O.

Handlers are adapters: they take the parameter model and this context, call the
data layer and ``core``, and return a typed result. Everything that touches the
world — the resolved configuration, the opened storage, the provider instances,
prompts and confirmations — is reached through here, which is what lets the
invariant tests run every command with a fake environment.
"""

from __future__ import annotations

import os
import sys
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pandas as pd

from sobres.config import Config, resolve
from sobres.data.base import FactorProvider, FxProvider, MacroProvider, PriceProvider
from sobres.data.cache import ObservationCache
from sobres.data.storage.base import OpenOptions, Storage, open_storage
from sobres.observability import get_logger
from sobres.settings import (
    ALPACA_ENVIRONMENT,
    ALPACA_KEY_ID,
    ALPACA_SECRET_KEY,
    EARNINGS_PROVIDER,
    FIXTURE_DIR,
    FRED_API_KEY,
    IMPLAUSIBLE_MOVE,
    MASSIVE_API_KEY,
    OPTIONS_PROVIDER,
    OPTIONS_REQUEST_BUDGET,
    PROVIDER_RETRY_ATTEMPTS,
    SLOW_QUERY_MS,
    YFINANCE_MIN_INTERVAL_MS,
)


@dataclass
class Context:
    config: Config
    environ: Mapping[str, str] = field(default_factory=lambda: dict(os.environ))
    refresh: bool = False
    fmt: str | None = None
    debug: bool = False
    interactive: bool = field(default_factory=lambda: bool(sys.stdin.isatty()))
    clock: Callable[[], datetime] = lambda: datetime.now(UTC)
    stderr: Any = field(default_factory=lambda: sys.stderr)
    stdin: Any = field(default_factory=lambda: sys.stdin)
    confirm: Callable[[str], bool] | None = None
    prompt: Callable[[str, bool], str] | None = None
    sources: dict[str, Any] = field(default_factory=dict)
    """Test doubles for provider sources keyed by provider name."""
    open_options: OpenOptions = field(default_factory=OpenOptions)
    pending_exit_code: int = 0
    """Set by a handler whose result renders normally but must exit non-zero (doctor)."""
    progress: Callable[[float, str], None] | None = None
    """Where a long computation's optional progress callback lands: a log line by default,
    a job update when 0004's runner supplies one. ``report_progress`` also checks cancellation."""
    cancel_requested: Callable[[], bool] | None = None
    surface: str = "cli"
    """Which adapter built this context: ``cli``, ``api`` or ``job``."""
    sleep: Callable[[float], None] = time.sleep
    """Where provider retries and pacing wait; tests replace it so nothing sleeps for real."""
    _storage: Storage | None = field(default=None, repr=False)
    _cache: ObservationCache | None = field(default=None, repr=False)
    _pacers: dict[str, Any] = field(default_factory=dict, repr=False)

    # ------------------------------------------------------------ construction
    @classmethod
    def build(
        cls,
        overrides: Mapping[str, Any] | None = None,
        environ: Mapping[str, str] | None = None,
        *,
        config_path: Path | None = None,
        **kwargs: Any,
    ) -> Context:
        env = dict(os.environ) if environ is None else dict(environ)
        config = resolve(overrides, env, path=config_path)
        return cls(config=config, environ=env, **kwargs)

    @property
    def log(self) -> Any:
        return get_logger("sobres.cli")

    def today(self) -> date:
        return self.clock().date()

    # ----------------------------------------------------------------- storage
    @property
    def storage(self) -> Storage:
        if self._storage is None:
            self._storage = open_storage(self.config.db_url, self.open_options)
        return self._storage

    @property
    def cache(self) -> ObservationCache:
        if self._cache is None:
            self._cache = ObservationCache(self.storage.observations, clock=self.clock)
        return self._cache

    def close(self) -> None:
        if self._storage is not None:
            self._storage.close()
            self._storage = None
            self._cache = None

    # --------------------------------------------------------------- providers
    def _source(self, provider: str) -> Any:
        if provider in self.sources:
            return self.sources[provider]
        fixture_dir = self.config.get(FIXTURE_DIR.key)
        if fixture_dir:
            from sobres.data.fixtures import fixture_source

            self.sources[provider] = fixture_source(provider, Path(str(fixture_dir)))
            return self.sources[provider]
        return None

    def retry_policy(self) -> Any:
        """The shared retry policy from ``provider_retry_attempts`` (0022)."""
        from sobres.data.ratelimit import RetryPolicy

        return RetryPolicy(attempts=max(1, int(self.config.get(PROVIDER_RETRY_ATTEMPTS.key))))

    def pacer(self, provider: str, min_interval_ms: int) -> Any:
        """One pacer per provider per context, so a command's loop shares it."""
        from sobres.data.ratelimit import Pacer

        if provider not in self._pacers:
            self._pacers[provider] = Pacer(
                max(0, min_interval_ms) / 1000.0, sleep=self.sleep, provider=provider
            )
        return self._pacers[provider]

    def price_provider(self) -> PriceProvider:
        from sobres.data.yfinance_provider import YFinanceProvider

        source = self._source("yfinance")
        # A recorded or injected source is not Yahoo; pace only the live one.
        interval = 0 if source is not None else int(self.config.get(YFINANCE_MIN_INTERVAL_MS.key))
        return YFinanceProvider(
            source=source,
            cache=self.cache,
            implausible_move=float(self.config.get(IMPLAUSIBLE_MOVE.key)),
            refresh=self.refresh,
            policy=self.retry_policy(),
            pacer=self.pacer("yfinance", interval),
            sleep=self.sleep,
        )

    def macro_provider(self) -> MacroProvider:
        from sobres.data.fred_provider import FredProvider

        return FredProvider(
            self.config.get(FRED_API_KEY.key),
            source=self._source("fred"),
            cache=self.cache,
            refresh=self.refresh,
        )

    def factor_provider(self) -> FactorProvider:
        from sobres.data.ken_french import KenFrenchProvider

        return KenFrenchProvider(
            source=self._source("ken_french"), cache=self.cache, refresh=self.refresh
        )

    def fx_provider(self) -> FxProvider:
        from sobres.data.ecb_provider import EcbProvider

        return EcbProvider(source=self._source("ecb"), cache=self.cache, refresh=self.refresh)

    def broker(self) -> Any:
        """The configured broker adapter: a test double from ``sources["broker"]``, the
        fixture simulator under ``SOBRES_FIXTURE_DIR``, else Alpaca with the configured keys."""
        from sobres.data.brokers.alpaca import AlpacaBroker

        if "broker" in self.sources:
            return self.sources["broker"]
        environment = str(self.config.get(ALPACA_ENVIRONMENT.key) or "paper")
        fixture_dir = self.config.get(FIXTURE_DIR.key)
        if fixture_dir:
            from sobres.data.fixtures import FixtureAlpacaSource

            key = "fixture.alpaca.state"
            source = FixtureAlpacaSource(
                Path(str(fixture_dir)),
                state=self.storage.kv.get(key),
                on_change=lambda state: self.storage.kv.set(key, state),
            )
            return AlpacaBroker(source, environment)
        from sobres.core.errors import ConfigurationError
        from sobres.data.brokers.alpaca import OBTAIN_URL, LiveAlpacaSource

        key_id = self.config.get(ALPACA_KEY_ID.key)
        secret = self.config.get(ALPACA_SECRET_KEY.key)
        if not key_id or not secret:
            raise ConfigurationError(
                f"{ALPACA_KEY_ID.env} / {ALPACA_SECRET_KEY.env} are not set.",
                hint=f"create paper keys at {OBTAIN_URL} then run: "
                "sobres config set alpaca_key_id <ID> and "
                "sobres config set alpaca_secret_key <KEY>",
            )
        return AlpacaBroker(
            LiveAlpacaSource(str(key_id), str(secret)), environment, clock=self.clock
        )

    def verify_broker_credentials(self, key_id: str, secret: str, environment: str) -> Any:
        """One ``GET /v2/account`` against the chosen Alpaca account; never raises.

        Here, not in the callers, because this module is the one composition root allowed
        to import the vendor adapter.
        """
        from sobres.data.brokers.alpaca import validate_credentials

        return validate_credentials(key_id, secret, environment)

    def ppp_provider(self) -> Any:
        from sobres.data.ppp_provider import OecdPppProvider, WorldBankPppProvider
        from sobres.settings import PPP_PROVIDER

        chosen = str(self.config.get(PPP_PROVIDER.key) or "worldbank")
        if chosen == "oecd":
            return OecdPppProvider(
                source=self._source("oecd"), cache=self.cache, refresh=self.refresh
            )
        return WorldBankPppProvider(
            source=self._source("worldbank"), cache=self.cache, refresh=self.refresh
        )

    # ------------------------------------------------------------ options (0018)
    def _options_world(self) -> Any | None:
        """The synthetic options world under ``SOBRES_FIXTURE_DIR``, or a test double."""
        if "options_world" in self.sources:
            return self.sources["options_world"]
        fixture_dir = self.config.get(FIXTURE_DIR.key)
        if fixture_dir and (Path(str(fixture_dir)) / "options" / "world.json").is_file():
            from sobres.data.options.fixture import FixtureOptionsWorld

            self.sources["options_world"] = FixtureOptionsWorld(Path(str(fixture_dir)))
            return self.sources["options_world"]
        return None

    def _massive_key(self) -> str:
        from sobres.core.errors import ConfigurationError

        key = self.config.get(MASSIVE_API_KEY.key)
        if not key:
            raise ConfigurationError(
                f"{MASSIVE_API_KEY.env} is not set.",
                hint="create a key at https://massive.com/dashboard/keys then run: "
                "sobres config set massive_api_key <KEY>",
            )
        return str(key)

    def underlying_closes(self, ticker: str, start: date, end: date) -> list[tuple[date, float]]:
        """Daily closes of an underlying: the synthetic world's, else the price provider's."""
        world = self._options_world()
        if world is not None:
            return list(world.closes(ticker, start, end))
        frame = self.price_provider().get_prices([ticker], start, end, field="close")
        series = frame[ticker].dropna()
        days = pd.DatetimeIndex(series.index)
        return [(d.date(), float(v)) for d, v in zip(days, series.to_numpy(), strict=True)]

    def options_artifacts_dir(self) -> Path:
        """Where options artifacts live: beside the database, else the user data directory."""
        url = self.config.db_url
        if url.startswith("sqlite:///"):
            return Path(url[len("sqlite:///") :]).parent / "artifacts" / "options"
        from sobres.data.options.artifacts import artifacts_dir

        return artifacts_dir()

    def options_source(self) -> Any:
        if "options" in self.sources:
            return self.sources["options"]
        world = self._options_world()
        if world is not None:
            return world

        def close_on(ticker: str, session: date) -> float:
            found = self.underlying_closes(ticker, session, session)
            if not found:
                from sobres.core.errors import InsufficientDataError

                raise InsufficientDataError(
                    f"no {ticker} close on {session}", hint="check the date"
                )
            return found[-1][1]

        from sobres.data.options.registry import build_options_source

        return build_options_source(
            str(self.config.get(OPTIONS_PROVIDER.key)),
            self._massive_key(),
            underlying_close=close_on,
            policy=self.retry_policy(),
            sleep=self.sleep,
        )

    def earnings_source(self) -> Any:
        if "earnings" in self.sources:
            return self.sources["earnings"]
        world = self._options_world()
        if world is not None:
            from sobres.data.options.fixture import FixtureEarnings

            return FixtureEarnings(world)
        from sobres.data.options.registry import build_earnings_source

        return build_earnings_source(
            str(self.config.get(EARNINGS_PROVIDER.key)),
            self._massive_key(),
            policy=self.retry_policy(),
            sleep=self.sleep,
        )

    def universe_source(self) -> Any:
        """Members with market cap and sector: the synthetic world's, else current-only
        yfinance fundamentals (every member flagged as-of-today)."""
        if "universe" in self.sources:
            return self.sources["universe"]
        world = self._options_world()
        if world is not None:
            return world
        from sobres.data.universe import FundamentalsUniverseSource

        return FundamentalsUniverseSource(self.price_provider())

    def dividend_source(self) -> Any:
        """Ex-dividend dates (0028): the synthetic world's, else yfinance (keyless)."""
        if "dividends" in self.sources:
            return self.sources["dividends"]
        world = self._options_world()
        if world is not None:
            return world
        return self.price_provider()

    def index_members(self, index: str) -> Any:
        """The ``--index`` membership (0027): None for ``all``; the synthetic world's own
        names when a fixture world is configured (it stands in for every index); otherwise
        the constituents file bundled with the package."""
        if index == "all":
            return None
        if "index" in self.sources:
            return self.sources["index"]
        world = self._options_world()
        if world is not None:
            from sobres.data.indexes import IndexMembership, canonical

            ids = frozenset(canonical(str(m["security_id"])) for m in world.doc["members"])
            return IndexMembership(index, "synthetic-world", self.today(), "synthetic", ids)
        from sobres.data.indexes import load_index

        return load_index(index)

    def request_budget(self) -> Any:
        """One provider-request budget per run, from ``SOBRES_OPTIONS_REQUEST_BUDGET``."""
        from sobres.data.options.base import RequestBudget

        limit = self.config.get(OPTIONS_REQUEST_BUDGET.key)
        return RequestBudget(limit=None if limit in (None, "") else int(limit))

    def reer_provider(self) -> Any:
        from sobres.data.ppp_provider import BisReerProvider

        return BisReerProvider(source=self._source("bis"), cache=self.cache, refresh=self.refresh)

    # --------------------------------------------------------------------- I/O
    def ask_confirm(self, question: str, *, default: bool = False) -> bool:
        if self.confirm is not None:
            return self.confirm(question)
        if not self.interactive:
            return default
        import typer

        return bool(typer.confirm(question, default=default))

    def ask(self, question: str, *, secret: bool = False, default: str = "") -> str:
        if self.prompt is not None:
            return self.prompt(question, secret)
        if not self.interactive:
            return default
        import typer

        answer = typer.prompt(question, default=default, hide_input=secret, show_default=False)
        return str(answer) if answer is not None else ""

    def note(self, message: str) -> None:
        """A human-facing line on stderr; never stdout."""
        print(message, file=self.stderr)

    @property
    def slow_query_ms(self) -> int:
        return int(self.config.get(SLOW_QUERY_MS.key))

    def report_progress(self, fraction: float, message: str) -> None:
        """Forward a core progress callback; raise ``JobCancelled`` at a checkpoint if asked."""
        if self.cancel_requested is not None and self.cancel_requested():
            from sobres.core.errors import JobCancelledError

            raise JobCancelledError("cancelled at a checkpoint")
        if self.progress is not None:
            self.progress(fraction, message)
        else:
            self.log.info("progress", fraction=round(fraction, 4), message=message)
