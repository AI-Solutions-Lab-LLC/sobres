"""List options stay greedy on every supported Python, 3.14 included (#182)."""

from __future__ import annotations

from typing import Optional

from sobres.registry import _is_list, _unwrap_optional, all_commands, build_parameters


def test_both_optional_spellings_unwrap_to_the_list() -> None:
    assert _unwrap_optional(Optional[list[str]]) == (list[str], True)  # noqa: UP045
    assert _unwrap_optional(list[str] | None) == (list[str], True)
    assert _is_list(list[str] | None)
    assert _unwrap_optional(list[str]) == (list[str], False)


def test_tickers_is_a_greedy_option() -> None:
    cmd = next(c for c in all_commands() if c.name == "options.universe")
    assert "--tickers" in build_parameters(cmd)[2]


def test_two_tickers_parse(cli) -> None:  # type: ignore[no-untyped-def]
    out = cli("options", "universe", "--tickers", "ALFA", "BETA", "--format", "json")
    assert "unexpected extra argument" not in out.output
