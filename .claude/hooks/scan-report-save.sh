#!/usr/bin/env bash
# PostToolUse hook (Claude Code): daily scan reports are saved in this repo.
#
# After a Bash call that ran `sobres options scan-report`, remind Claude to save the workbook
# and JSON under runs/options-scan-report/ and to commit and push them, when the run wrote
# elsewhere or when report files in that folder are not committed yet.
# Rule: .claude/rules/options-scan-report-storage.md
set -u
input="$(cat)"
# shellcheck disable=SC2016
printf '%s' "$input" | python3 -c '
import json, os, re, subprocess, sys

FOLDER = "runs/options-scan-report"
try:
    event = json.load(sys.stdin)
except ValueError:
    sys.exit(0)
if str(event.get("tool_name") or "") != "Bash":
    sys.exit(0)
command = str((event.get("tool_input") or {}).get("command") or "")
if not re.search(r"\boptions\s+scan-report\b", command) or "--help" in command:
    sys.exit(0)
root = os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()
problems = []
out = re.search(r"--out[= ]+(\S+)", command)
if out is None:
    problems.append("the run had no --out, so no file was saved")
elif FOLDER not in out.group(1).strip(chr(34) + chr(39)):
    problems.append(f"the run wrote to {out.group(1)}, not {FOLDER}/")
status = subprocess.run(
    ["git", "-C", root, "status", "--porcelain", "-uall", "--", FOLDER],
    capture_output=True, text=True,
)
pending = [line[3:] for line in status.stdout.splitlines() if line.strip()]
if pending:
    problems.append("not committed yet: " + ", ".join(sorted(pending)))
if not problems:
    sys.exit(0)
message = (
    "Scan reports are saved in this repo (.claude/rules/options-scan-report-storage.md): "
    + "; ".join(problems)
    + f". Save <date> - Options Scanner.xlsx and its .json under {FOLDER}/, commit them "
    "(chore(reports): options scan-report <date>) and push; on main use the "
    "reports/options-scan-report branch."
)
print(json.dumps({"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": message}}))
'
