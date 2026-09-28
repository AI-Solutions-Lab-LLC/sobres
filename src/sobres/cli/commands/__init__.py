"""Command declarations. Importing this package registers every command."""

import importlib

MODULES: tuple[str, ...] = (
    "analyze",
    "cache",
    "cloud_run",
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
    "plan",
    "portfolio",
    "ppp",
    "run",
    "secrets",
    "serve",
    "trade",
    "uninstall",
    "upgrade",
    "watchlist",
)

for _name in MODULES:
    importlib.import_module(f"{__name__}.{_name}")
