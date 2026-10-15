"""The ``options-scan-report`` Claude Code skill (0028): discoverable, honest about the CLI,
and held to its guardrails by text checks.

Every ``sobres ...`` line in the skill's fenced blocks is resolved through the real Click
command tree, so renaming the command or one of its flags fails here.
"""

from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
import typer
import yaml

from sobres.cli.main import app

REPO = Path(__file__).resolve().parents[2]
SKILL = REPO / ".claude" / "skills" / "options-scan-report" / "SKILL.md"
FENCE = re.compile(r"```[a-z]*\n(.*?)```", re.DOTALL)
STEP = re.compile(r"^## ", re.MULTILINE)


def _text() -> str:
    return SKILL.read_text(encoding="utf-8")


def _frontmatter(text: str) -> dict[str, str]:
    match = re.match(r"^---\n(.*?)\n---\n", text, re.DOTALL)
    assert match, "the skill has no YAML frontmatter"
    loaded = yaml.safe_load(match.group(1))
    assert isinstance(loaded, dict)
    return loaded


def _commands(text: str) -> list[list[str]]:
    lines = []
    for block in FENCE.findall(text):
        for line in block.splitlines():
            if line.strip().startswith("sobres"):
                lines.append(shlex.split(line.strip()))
    return lines


def _resolve(tokens: list[str]) -> tuple[Any, list[str]]:
    """The Click command ``tokens`` name, and the flags given to it.

    Typer vendors its own Click, so groups are recognized by ``get_command``, not by type.
    """
    command: Any = typer.main.get_command(app)
    rest = tokens[1:]
    while rest and hasattr(command, "get_command") and not rest[0].startswith("-"):
        sub = command.get_command(None, rest[0])
        assert sub is not None, f"`{' '.join(tokens)}`: no command {rest[0]!r}"
        command, rest = sub, rest[1:]
    return command, [t.split("=")[0] for t in rest if t.startswith("--")]


def test_sk1_skill_is_discoverable_and_well_formed() -> None:
    """Scenario: SK1 The skill is discoverable and well-formed."""
    assert SKILL.is_file()
    meta = _frontmatter(_text())
    assert meta["name"] == "options-scan-report"
    assert len(meta["description"]) < 1024
    assert "research only" in meta["description"].lower()
    agents = (REPO / "AGENTS.md").read_text(encoding="utf-8")
    assert "(.claude/skills/options-scan-report/SKILL.md)" in agents


def test_sk2_every_command_and_flag_the_skill_names_exists() -> None:
    """Scenario: SK2 Every command the skill names exists."""
    found = _commands(_text())
    assert found, "the skill names no sobres command"
    seen: set[str] = set()
    for tokens in found:
        command, flags = _resolve(tokens)
        opts = {o for p in command.params for o in (*p.opts, *p.secondary_opts)}
        for flag in flags:
            assert flag in opts, f"`{' '.join(tokens)}`: {flag} is not an option of {command.name}"
        seen.add(command.name or "")
        seen.update(flags)
    for required in ("scan-report", "--out", "--overwrite", "--format", "doctor"):
        assert required in seen, required


@pytest.mark.parametrize(
    "tokens",
    [
        ["sobres", "options", "scan-reports", "--out", "x"],  # a renamed command
        ["sobres", "options", "scan-report", "--outdir", "x"],  # a renamed flag
    ],
)
def test_sk2_a_renamed_command_or_flag_fails(tokens: list[str]) -> None:
    with pytest.raises(AssertionError):
        command, flags = _resolve(tokens)
        opts = {o for p in command.params for o in p.opts}
        assert all(f in opts for f in flags)


def test_sk3_preflight_steps() -> None:
    """Scenario: SK3 Pre-flight steps are in the skill."""
    text = _text()
    commands = [" ".join(t) for t in _commands(text)]
    assert commands[0] == "sobres --version" and commands[1] == "sobres doctor"
    report = next(i for i, c in enumerate(commands) if "scan-report" in c)
    assert report > 1
    lowered = text.lower()
    assert "stop on a failing" in lowered
    for word in ("options", "massive", "yfinance"):
        assert word in lowered.split("## step 3")[0], word
    assert "quote that line's own fix" in lowered


def test_sk6_verification_and_summary_steps() -> None:
    """Scenario: SK6 Verification and summary steps are in the skill (0029: the workbook)."""
    text = _text()
    verify = text.split("## Step 5. Verify the workbook")[1].split("## Step 5b")[0]
    for phrase in (
        "exists",
        "Open the `.xlsx`",
        "check the header cells",
        "The row count",
        "equal the number of\n   `rows` in the JSON",
        "does not contain the disclaimer",
    ):
        assert phrase in verify, phrase
    assert ".csv" not in text
    for field in (
        "run_date",
        "target_date",
        "rate.continuous",
        "rate.observed",
        "coverage.rows",
        "coverage.excluded_by_reason",
        "`Dividend`",
        "`Insufficient History`",
    ):
        assert field in text, field
    summary = text.split("## Step 6")[1].split("## Step 7")[0]
    last = summary.strip().split("\n\n")[-1]
    assert last.startswith('End with: "Research only: not investment advice.')
    assert "--format json" in text and "never from the clock" in text


def test_sk4_exit_codes_are_mapped() -> None:
    """Scenario: SK4 Failures map to the documented exit codes."""
    failures = _text().split("## Step 7")[1].split("## Daily automation")[0]
    assert "**2, usage**" in failures and "--overwrite" in failures and "--as-of" in failures
    assert "**3, configuration**" in failures
    assert "`sobres init`" in failures and "`sobres config`" in failures
    assert "**4, provider**" in failures and "--index" in failures and "--tickers" in failures
    assert "**5, data or rate**" in failures
    assert "quote the command's own" in failures and "rather than\nparaphrasing" in failures


def test_sk5_guardrails() -> None:
    """Scenario: SK5 Guardrails are stated and enforced by text checks."""
    text = _text()
    for tokens in _commands(text):
        line = " ".join(tokens)
        for banned in (
            "sobres trade",
            "options position record",
            "options position close",
            "config set",
            "sobres init",
        ):
            assert banned not in line, line
    for step in STEP.split(text):
        if "--overwrite" in "".join(FENCE.findall(step)):
            assert "user asked" in step, "--overwrite appears in a step without the user's ask"
    lowered = text.lower()
    assert ("cron" in lowered or "launchd" in lowered) and "windows task scheduler" in lowered
    assert "cloud routine is out of scope" in lowered
    assert "never place" in lowered and "never edit settings" in lowered


def test_sk8_tracker_step_and_limits() -> None:
    """Scenario: SK8 Tracker step and limits (0029)."""
    text = _text()
    commands = [" ".join(t) for t in _commands(text)]
    report = next(c for c in commands if "scan-report" in c and "--overwrite" not in c)
    tracker = next(c for c in commands if "position tracker" in c)
    out = report.split("--out ")[1].split()[0]
    assert f"--out {out}" in tracker
    assert commands.index(tracker) > commands.index(report)
    step = " ".join(text.split("## Step 5b")[1].split("## Step 5a")[0].split())
    assert "Report the open positions" in step and "within two sessions" in step
    lowered = text.lower()
    for banned in ("options position record", "options position close", "send_message"):
        assert banned not in lowered, banned
    assert "never send email" in lowered


# --- where the reports are kept (.claude/rules/options-scan-report-storage.md) -------------

REPORTS = REPO / "runs" / "options-scan-report"
HOOK = REPO / ".claude" / "hooks" / "scan-report-save.sh"


def test_the_skill_saves_reports_in_this_repo() -> None:
    text = _text()
    assert "--out runs/options-scan-report" in text
    assert "git push" in text and "reports/options-scan-report" in text
    assert "## Step 5a. Save the report in this repo" in text
    rule = REPO / ".claude" / "rules" / "options-scan-report-storage.md"
    assert rule.is_file() and "runs/options-scan-report/" in rule.read_text(encoding="utf-8")
    settings = json.loads((REPO / ".claude" / "settings.json").read_text(encoding="utf-8"))
    commands = [h["command"] for e in settings["hooks"]["PostToolUse"] for h in e["hooks"]]
    assert any("scan-report-save.sh" in c for c in commands)


def test_saved_reports_pair_a_workbook_with_its_json() -> None:
    """From 0029 a saved day is ``<R> - Options Scanner.xlsx`` beside its JSON."""
    from openpyxl import load_workbook

    workbooks = sorted(REPORTS.glob("* - Options Scanner*.xlsx"))
    for path in workbooks:
        doc = json.loads(path.with_suffix(".json").read_text(encoding="utf-8"))
        assert path.name.startswith(doc["run_date"])
        sheet = load_workbook(path).active
        assert sheet is not None and sheet["A2"].value == "Ticker"
        tickers = [v for (v,) in sheet.iter_rows(min_row=3, max_col=1, values_only=True) if v]
        assert tickers == [r["Ticker"] for r in doc["rows"]]
    assert workbooks or sorted(REPORTS.glob("*-options-scan-report*.csv")), "no saved report"


def test_saved_reports_pair_a_book1_csv_with_its_json() -> None:
    """The 0028 days, saved before the workbook replaced the CSV file."""
    csvs = sorted(REPORTS.glob("*-options-scan-report*.csv"))
    for path in csvs:
        lines = path.read_text(encoding="utf-8").split("\n")
        assert lines[0].startswith(",,,,,ATM ") and lines[1].endswith("Exclude Reason")
        doc = json.loads(path.with_suffix(".json").read_text(encoding="utf-8"))
        assert doc["file"] == path.relative_to(REPO).as_posix()
        assert len([x for x in lines[2:] if x]) == len(doc["rows"])
        assert path.name.startswith(doc["run_date"])


def _hook(command: str, root: Path) -> str:
    event = {"tool_name": "Bash", "tool_input": {"command": command}}
    done = subprocess.run(
        ["bash", str(HOOK)],
        input=json.dumps(event),
        capture_output=True,
        text=True,
        env={**os.environ, "CLAUDE_PROJECT_DIR": str(root)},
        check=True,
    )
    return done.stdout


@pytest.mark.skipif(sys.platform == "win32", reason="the hook is a bash script run by Claude Code")
def test_the_hook_reminds_only_after_an_unsaved_scan_report(tmp_path: Path) -> None:
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    assert _hook("ls -la", tmp_path) == ""
    assert _hook("sobres options scan-report --help", tmp_path) == ""
    assert _hook("sobres options scan-report --out runs/options-scan-report", tmp_path) == ""
    elsewhere = json.loads(_hook("sobres options scan-report --out ~/x", tmp_path))
    text = elsewhere["hookSpecificOutput"]["additionalContext"]
    assert "not runs/options-scan-report/" in text and "commit" in text
    folder = tmp_path / "runs" / "options-scan-report"
    folder.mkdir(parents=True)
    (folder / "2026-10-07-options-scan-report.csv").write_text("x\n", encoding="utf-8")
    pending = _hook("sobres options scan-report --out runs/options-scan-report", tmp_path)
    assert "not committed yet: runs/options-scan-report/2026-10-07" in pending


def test_mx_checks_scheduler_and_liquid_universe_in_the_skills() -> None:
    """0031 task 14: the skill runs the 12:00 and 15:00 checks and schedules them; the backtest
    skill makes the liquid universe before a max-itm-call run; neither records anything."""
    text = _text()
    commands = [" ".join(t) for t in _commands(text)]
    assert any(c.startswith("sobres options check --at 12:00") for c in commands)
    assert any(c.startswith("sobres options check --at 15:00") for c in commands)
    automation = text.split("## Daily automation")[1].split("## Guardrails")[0]
    for time_of_day in ("12:00", "15:00", "16:30", "0 12 * * 1-5", "0 15 * * 1-5"):
        assert time_of_day in automation, time_of_day
    step = text.split("## Step 8")[1].split("## Daily automation")[0]
    assert "decides only" in step and "stale" in step
    backtest = (REPO / ".claude" / "skills" / "backtest" / "SKILL.md").read_text(encoding="utf-8")
    bt_commands = [" ".join(t) for t in _commands(backtest)]
    liquid = next(i for i, c in enumerate(bt_commands) if "options liquid-universe" in c)
    run = next(i for i, c in enumerate(bt_commands) if "backtest run max-itm-call-v1" in c)
    assert liquid < run and "--universe-file" in bt_commands[run]
