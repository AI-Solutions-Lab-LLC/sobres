"""Command declarations. Importing this package registers every command."""

import importlib

MODULES: tuple[str, ...] = (
    "analyze",
    "backtest",
    "cache",
    "commands",
    "config",
    "data",
    "db",
    "deploy",
    "doctor",
    "econ",
    "fx",
    "init",
    "optimize",
    "options",
    "options_scan_report",
    "options_position_tracker",
    "plan",
    "portfolio",
    "ppp",
    "run",
    "serve",
    "trade",
    "uninstall",
    "upgrade",
    "watchlist",
)

for _name in MODULES:
    importlib.import_module(f"{__name__}.{_name}")
