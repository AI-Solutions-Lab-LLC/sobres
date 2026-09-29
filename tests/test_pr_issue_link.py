"""Every pull request closes an issue: the CI gate and the agent hook (issue #104).

Rule: .claude/rules/pr-issue-link.md.
"""

from __future__ import annotations

import importlib.util
import json
import shutil
import subprocess
import sys
from pathlib import Path
from types import ModuleType

import pytest

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / ".github" / "scripts" / "check_pr_issue_link.py"
HOOK = REPO / ".claude" / "hooks" / "pr-issue-link.sh"

posix_only = pytest.mark.skipif(
    sys.platform == "win32" or shutil.which("bash") is None, reason="the hook is a bash script"
)


def _gate() -> ModuleType:
    spec = importlib.util.spec_from_file_location("check_pr_issue_link", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# --------------------------------------------------------------------------- CI gate
@pytest.mark.parametrize(
    "body",
    [
        "Closes #12",
        "fixes #3",
        "Resolves: #40",
        "Closes AI-Solutions-Lab-LLC/sobres#88",
        "Fixes https://github.com/AI-Solutions-Lab-LLC/sobres/issues/9",
        "## What\n\nA fix.\n\nclosed #5\n",
    ],
)
def test_a_closing_keyword_passes_when_the_api_count_is_unavailable(body: str) -> None:
    assert _gate().issue_link_error(body, "someone", "") is None


@pytest.mark.parametrize("body", ["", "Refs #12", "Part of #12", "#12", "closes nothing"])
def test_no_closing_keyword_fails(body: str) -> None:
    error = _gate().issue_link_error(body, "someone", "")
    assert error is not None and "gh issue create" in error and "Closes #<n>" in error


def test_the_github_count_wins_over_the_body() -> None:
    gate = _gate()
    assert gate.issue_link_error("no keyword; linked in the sidebar", "someone", "1") is None
    # A keyword pointing at an issue that does not exist links nothing: GitHub reports 0.
    assert gate.issue_link_error("Closes #99999", "someone", "0") is not None
    assert gate.issue_link_error("Closes #99999", "someone", "0", "0") is not None


def test_a_stacked_pr_passes_on_the_keyword_count_alone() -> None:
    # GitHub records no closingIssuesReferences while the base is not main (issue #148), so
    # the workflow's own count of existing issues named by closing keywords must carry it.
    gate = _gate()
    assert gate.issue_link_error("Closes #121", "someone", "0", "1") is None
    assert gate.issue_link_error("Closes #121", "someone", "", "1") is None
    # The keyword count is authoritative when it ran: none of the named issues exist.
    assert gate.issue_link_error("Closes #121", "someone", "", "0") is not None


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        ("Closes #12", ["AI-Solutions-Lab-LLC/sobres#12"]),
        ("fixes org/repo#4", ["org/repo#4"]),
        ("Resolves: https://github.com/a/b/issues/9", ["a/b#9"]),
        (
            "Closes #12\n\nCloses #12\nFixes #3",
            ["AI-Solutions-Lab-LLC/sobres#12", "AI-Solutions-Lab-LLC/sobres#3"],
        ),
        ("Refs #12, part of #3", []),
    ],
)
def test_closing_references_name_each_issue_once(body: str, expected: list[str]) -> None:
    assert _gate().closing_references(body, "AI-Solutions-Lab-LLC/sobres") == expected


def test_the_references_mode_prints_one_per_line() -> None:
    env = {
        "PR_BODY": "Closes #7 and fixes other/repo#2",
        "GITHUB_REPOSITORY": "AI-Solutions-Lab-LLC/sobres",
        "PATH": "",
    }
    out = subprocess.run(
        [sys.executable, str(SCRIPT), "--references"],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert out.returncode == 0
    assert out.stdout.splitlines() == ["AI-Solutions-Lab-LLC/sobres#7", "other/repo#2"]


def test_bots_are_exempt() -> None:
    assert _gate().issue_link_error("Bump actions", "dependabot[bot]", "0") is None


def test_the_script_exits_non_zero_with_an_annotation() -> None:
    env = {"PR_BODY": "tidy", "PR_AUTHOR": "someone", "LINKED_ISSUES": "0", "PATH": ""}
    failed = subprocess.run(
        [sys.executable, str(SCRIPT)], env=env, capture_output=True, text=True, check=False
    )
    assert failed.returncode == 1 and failed.stdout.startswith("::error::issue gate:")
    env["LINKED_ISSUES"] = "2"
    passed = subprocess.run(
        [sys.executable, str(SCRIPT)], env=env, capture_output=True, text=True, check=False
    )
    assert passed.returncode == 0


# ------------------------------------------------------------------------ agent hook
def _hook(payload: object, cwd: Path) -> str:
    result = subprocess.run(
        ["bash", str(HOOK)],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        cwd=cwd,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    return result.stdout


def _denied(out: str) -> bool:
    if not out.strip():
        return False
    decision = json.loads(out)["hookSpecificOutput"]
    assert decision["hookEventName"] == "PreToolUse"
    return bool(decision["permissionDecision"] == "deny")


def _bash(command: str) -> dict[str, object]:
    return {"tool_name": "Bash", "tool_input": {"command": command}}


@posix_only
@pytest.mark.parametrize(
    ("command", "denied"),
    [
        ('gh pr create --title x --body "Closes #12"', False),
        ('gh pr create --title x --body "does stuff"', True),
        ('gh pr create --title x --body "Refs #12"', True),
        ('cd repo && gh pr create --body "tidy"', True),
        ('SKIP=1 gh pr create --body "tidy"', True),
        ("gh pr create --body \"$(cat <<'EOF'\nWhy\n\nFixes org/repo#4\nEOF\n)\"", False),
        ('gh issue create --title x --body "hooks deny `gh pr create` without a link"', False),
        ('echo "gh pr create later"', False),
        ("gh pr list", False),
        ("pytest -q", False),
    ],
)
def test_the_hook_denies_only_unlinked_pr_creation(
    command: str, denied: bool, tmp_path: Path
) -> None:
    assert _denied(_hook(_bash(command), tmp_path)) is denied


@posix_only
def test_the_hook_reads_body_files_and_the_mcp_tool(tmp_path: Path) -> None:
    (tmp_path / "ok.md").write_text("Summary\n\nCloses #7\n", encoding="utf-8")
    (tmp_path / "bad.md").write_text("Summary\n", encoding="utf-8")
    assert not _denied(_hook(_bash("gh pr create -t x -F ok.md"), tmp_path))
    assert _denied(_hook(_bash("gh pr create -t x --body-file=bad.md"), tmp_path))
    mcp = "mcp__github__create_pull_request"
    assert _denied(_hook({"tool_name": mcp, "tool_input": {"body": "tidy"}}, tmp_path))
    assert not _denied(_hook({"tool_name": mcp, "tool_input": {"body": "Closes #1"}}, tmp_path))


@posix_only
def test_the_deny_message_says_how_to_fix_it(tmp_path: Path) -> None:
    reason = json.loads(_hook(_bash("gh pr create --body x"), tmp_path))["hookSpecificOutput"][
        "permissionDecisionReason"
    ]
    for step in ("gh issue list", "gh issue create", "Closes #<n>", "pr-issue-link.md"):
        assert step in reason


def test_both_harnesses_run_the_hook() -> None:
    claude = json.loads((REPO / ".claude" / "settings.json").read_text(encoding="utf-8"))
    codex = json.loads((REPO / ".codex" / "hooks.json").read_text(encoding="utf-8"))
    for config in (claude, codex):
        commands = [
            hook["command"] for entry in config["hooks"]["PreToolUse"] for hook in entry["hooks"]
        ]
        assert any(".claude/hooks/pr-issue-link.sh" in c for c in commands)
    assert (REPO / ".claude" / "rules" / "pr-issue-link.md").exists()


@posix_only
def test_an_unreadable_body_file_is_left_to_ci(tmp_path: Path) -> None:
    # A path built from a shell variable cannot be read before the command runs. The hook
    # must not guess: it lets the call through with a note, and the CI gate decides.
    out = json.loads(_hook(_bash("gh pr create --body-file $UNSET_DIR/body.md"), tmp_path))
    decision = out["hookSpecificOutput"]
    assert "permissionDecision" not in decision
    assert "could not read the PR body file" in decision["additionalContext"]
