#!/usr/bin/env bash
# PreToolUse hook (Claude Code and Codex): every buy or sell an agent sends is a limit order.
#
# Denies, in a Bash call:
#   - `sobres trade order|close|execute|...` with `--type market`, `--type stop` or
#     `--type trailing_stop` (a stop fills at market once triggered), a bracket stop-loss with
#     no limit price, or no limit price at all (`trade replace` and `--help` excepted);
#   - a direct Alpaca `/v2/orders` call (curl, a Python heredoc) whose body says type
#     market/stop/trailing_stop, or a POST to `/v2/orders` with no `limit_price`.
# Limit and stop-limit orders pass. Rule: .claude/rules/limit-orders-only.md
#
# Same contract as pr-issue-link.sh: JSON on stdin, a PreToolUse deny object on stdout.
set -u
input="$(cat)"
# shellcheck disable=SC2016
printf '%s' "$input" | python3 -c '
import json, re, sys

RULE = "Rule: .claude/rules/limit-orders-only.md. Skill: .claude/skills/alpaca-trade/SKILL.md."
try:
    event = json.load(sys.stdin)
except ValueError:
    sys.exit(0)
args = event.get("tool_input") or {}
if not isinstance(args, dict):
    sys.exit(0)
command = args.get("command")
if isinstance(command, list):  # Codex shell calls pass argv: ["bash", "-lc", "<script>"]
    argv = [str(c) for c in command]
    command = argv[-1] if len(argv) >= 3 and argv[-2] in ("-c", "-lc") else " ".join(argv)
command = str(command or "")
lc = command.lower()


def deny(why):
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "deny",
        "permissionDecisionReason": (
            f"Blocked: {why} Agents place limit orders only: price at or near the mid, "
            "for example `sobres trade order <SYMBOL> --side buy --qty 1 --type limit "
            f"--limit-price <p>`, or a stop_limit. {RULE}"
        ),
    }}))
    sys.exit(0)


# Only `sobres` in command position counts (also .venv/bin/sobres and python -m sobres), so
# an issue body or commit message that merely mentions the command is not mistaken for it.
TRADE = re.compile(
    r"(?:^|[;&|(\n]|\$\()\s*(?:\w+=\S*\s+)*(?:\S*/)?(?:sobres|python3?\s+-m\s+sobres)\b"
    r"[^\n;&|]*?\btrade\s+(order|close|execute|replace|submit|buy|sell)\b"
)
for m in TRADE.finditer(lc):
    segment = re.split(r"[\n;&|]", lc[m.end():], maxsplit=1)[0]
    if re.search(r"(^|\s)--help\b", segment):
        continue
    if re.search(r"--(order-)?type[\s=]+market\b", segment):
        deny("a market order.")
    if re.search(r"--(order-)?type[\s=]+(stop|trailing[_-]stop)\b", segment):
        deny("a stop or trailing-stop order, which fills at market once triggered.")
    if "--stop-loss" in segment and "--stop-loss-limit" not in segment:
        deny("a bracket stop-loss with no limit price, which fills at market.")
    if m.group(1) != "replace" and not re.search(
        r"--limit-price|--limit-offset|--(order-)?type[\s=]+(stop_)?limit\b", segment
    ):
        deny(f"`sobres trade {m.group(1)}` with no limit price would go out as a market order.")

if "/v2/orders" in lc:
    compact = re.sub(r"\s+", "", lc)
    if re.search(r"[\"\x27]type[\"\x27]:[\"\x27](market|stop|trailing_stop)[\"\x27]", compact) or re.search(
        r"\btype=(market|stop|trailing_stop)\b", compact
    ):
        deny("a direct Alpaca order of type market, stop or trailing_stop.")
    posts = re.search(r"-x\s*post\b|--request\s*post\b|[\"\x27]post[\"\x27]|\.post\(", lc)
    if posts and "limit_price" not in compact:
        deny("a direct POST to Alpaca /v2/orders with no limit_price.")
sys.exit(0)
'
