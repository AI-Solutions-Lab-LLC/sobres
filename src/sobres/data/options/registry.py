"""The adapters behind the ``options_provider`` and ``earnings_provider`` choices.

A choice declared in ``settings.py`` must have a builder here (a test enforces it), so
adding a vendor is one entry per table and no call site changes.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from sobres.core.errors import UsageError
from sobres.data.options.base import EarningsCalendarSource, OptionsDataSource
from sobres.data.options.massive import (
    EARNINGS_PROVIDER,
    OPTIONS_PROVIDER,
    MassiveBenzingaEarnings,
    MassiveOptionsSource,
)

OPTIONS_BUILDERS: dict[str, Callable[..., OptionsDataSource]] = {
    OPTIONS_PROVIDER: MassiveOptionsSource,
}
EARNINGS_BUILDERS: dict[str, Callable[..., EarningsCalendarSource]] = {
    EARNINGS_PROVIDER: MassiveBenzingaEarnings,
}


def build_options_source(name: str, api_key: str, **kwargs: Any) -> OptionsDataSource:
    """``kwargs`` carry ``underlying_close`` and, in tests, ``client`` and ``clock``."""
    if name not in OPTIONS_BUILDERS:
        raise UsageError(
            f"unknown options provider {name!r}; choose one of {sorted(OPTIONS_BUILDERS)}"
        )
    return OPTIONS_BUILDERS[name](api_key, **kwargs)


def build_earnings_source(name: str, api_key: str, **kwargs: Any) -> EarningsCalendarSource:
    if name not in EARNINGS_BUILDERS:
        raise UsageError(
            f"unknown earnings provider {name!r}; choose one of {sorted(EARNINGS_BUILDERS)}"
        )
    return EARNINGS_BUILDERS[name](api_key, **kwargs)
