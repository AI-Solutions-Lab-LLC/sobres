"""Gate for commands that act on this machine and so run only from a shell."""

from __future__ import annotations

from sobres.cli.context import Context
from sobres.core.errors import UsageError


def terminal_only(ctx: Context, command: str) -> None:
    """Refuse a command reached through the HTTP API rather than the terminal."""
    if ctx.surface == "api":
        raise UsageError(
            f"`sobres {command}` is a terminal command",
            hint="run it from a shell on this machine",
        )
