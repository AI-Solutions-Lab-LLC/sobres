"""Agents place limit orders only: the PreToolUse hook (issue #206).

Rule: .claude/rules/limit-orders-only.md.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
HOOK = REPO / ".claude" / "hooks" / "limit-orders-only.sh"

pytestmark = pytest.mark.skipif(
    sys.platform == "win32" or shutil.which("bash") is None, reason="the hook is a bash script"
)


def _denied(payload: object) -> bool:
    result = subprocess.run(
        ["bash", str(HOOK)],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    if not result.stdout.strip():
        return False
    decision = json.loads(result.stdout)["hookSpecificOutput"]
    assert decision["hookEventName"] == "PreToolUse"
    assert "limit-orders-only.md" in decision["permissionDecisionReason"]
    return bool(decision["permissionDecision"] == "deny")


def _bash(command: str) -> dict[str, object]:
    return {"tool_name": "Bash", "tool_input": {"command": command}}


OPT = "DXCM261120C00090000"


@pytest.mark.parametrize(
    ("command", "denied"),
    [
        # limit and stop-limit orders pass
        (f"sobres trade order {OPT} --side buy --qty 1 --type limit --limit-price 3.40", False),
        ("sobres trade order AAPL --side buy --qty 1 --limit-price 200", False),
        (
            "sobres trade order AAPL --side buy --qty 1 --type stop_limit "
            "--stop-price 100 --limit-price 101",
            False,
        ),
        ("sobres trade close CNC261113C00068000 --type limit --limit-price 4.10 --yes", False),
        (
            "sobres trade order AAPL --side buy --qty 1 --type limit --limit-price 200 "
            "--order-class bracket --take-profit 220 --stop-loss 190 --stop-loss-limit 189",
            False,
        ),
        ("sobres trade replace 52bdc259 --limit-price 3.45", False),
        (".venv/bin/sobres trade order AAPL --side sell --qty 1 --limit-price 210", False),
        # market, stop and trailing-stop orders, and orders with no limit price, are denied
        ("sobres trade order AAPL --side buy --qty 1 --type market", True),
        ("sobres trade order AAPL --side buy --qty 1 --type=market", True),
        ("sobres trade order AAPL --side buy --qty 1", True),
        ("sobres trade order AAPL --side buy --qty 1 --type stop --stop-price 100", True),
        (
            "sobres trade order AAPL --side sell --qty 1 --type trailing_stop --trail-percent 5",
            True,
        ),
        (
            "sobres trade order AAPL --side buy --qty 1 --type limit --limit-price 200 "
            "--order-class bracket --take-profit 220 --stop-loss 190",
            True,
        ),
        ("sobres trade close CNC261113C00068000 --yes", True),
        ("sobres trade execute core --budget 1000 --yes", True),
        ("cd repo && sobres --debug trade order AAPL --side buy --qty 1", True),
        ("python -m sobres trade order AAPL --side buy --qty 1 --type market", True),
        # reads, previews, help and text that only mentions the command pass
        ("sobres trade order --help", False),
        ("sobres trade positions", False),
        ("sobres trade preview core --budget 1000", False),
        ("sobres trade orders --open", False),
        ("gh issue create --body 'sobres trade order AAPL --type market is blocked'", False),
        ("git commit -m 'docs: sobres trade close needs --limit-price'", False),
    ],
)
def test_the_sobres_cli_only_sends_limit_orders(command: str, denied: bool) -> None:
    assert _denied(_bash(command)) is denied


@pytest.mark.parametrize(
    ("command", "denied"),
    [
        (
            "curl -X POST https://paper-api.alpaca.markets/v2/orders "
            '-d \'{"symbol":"AAPL","qty":"1","side":"buy","type":"market","time_in_force":"day"}\'',
            True,
        ),
        (
            "python - <<EOF\nbody = {'symbol': 'X', 'qty': '1', 'side': 'buy'}\n"
            "b._source.request('POST', b._base + '/v2/orders', json=body)\nEOF",
            True,
        ),
        (
            "python - <<EOF\nbody = {'symbol': 'X', 'qty': '1', 'side': 'buy', "
            "'type': 'stop', 'stop_price': '9'}\n"
            "b._source.request('POST', b._base + '/v2/orders', json=body)\nEOF",
            True,
        ),
        (
            "python - <<EOF\nbody = {'symbol': 'X', 'qty': '1', 'side': 'buy', "
            "'type': 'limit', 'limit_price': '3.40', 'time_in_force': 'day'}\n"
            "b._source.request('POST', b._base + '/v2/orders', json=body)\nEOF",
            False,
        ),
        ("curl https://paper-api.alpaca.markets/v2/orders?status=open", False),
    ],
)
def test_direct_alpaca_order_calls_must_be_limit_orders(command: str, denied: bool) -> None:
    assert _denied(_bash(command)) is denied


def test_codex_argv_commands_are_checked() -> None:
    payload = {
        "tool_name": "shell",
        "tool_input": {"command": ["bash", "-lc", "sobres trade order AAPL --side buy --qty 1"]},
    }
    assert _denied(payload)


def test_both_harnesses_register_the_hook() -> None:
    claude = json.loads((REPO / ".claude" / "settings.json").read_text(encoding="utf-8"))
    codex = json.loads((REPO / ".codex" / "hooks.json").read_text(encoding="utf-8"))
    for config in (claude, codex):
        commands = [
            hook["command"] for entry in config["hooks"]["PreToolUse"] for hook in entry["hooks"]
        ]
        assert any("limit-orders-only.sh" in c for c in commands)
