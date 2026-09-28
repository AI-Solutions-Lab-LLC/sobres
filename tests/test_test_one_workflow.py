"""The "Run selected tests" workflow re-runs only the failing tests on one runner (#111)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

WORKFLOW = Path(__file__).resolve().parents[1] / ".github" / "workflows" / "test-one.yml"


def _load() -> dict[Any, Any]:
    doc: dict[Any, Any] = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    return doc


def test_it_runs_only_when_dispatched_with_the_tests_the_os_and_the_python() -> None:
    doc = _load()
    triggers = doc[True]  # PyYAML reads the bare `on:` key as boolean True
    assert list(triggers) == ["workflow_dispatch"]
    inputs = triggers["workflow_dispatch"]["inputs"]
    assert inputs["tests"]["required"] is True
    assert "windows-latest" in inputs["os"]["options"]
    assert inputs["python"]["options"] == ["3.11", "3.12", "3.13"]
    assert doc["permissions"] == {"contents": "read"}


def test_test_ids_reach_pytest_as_arguments_never_as_shell_text() -> None:
    step = next(
        s for s in _load()["jobs"]["selected"]["steps"] if s.get("name", "").startswith("pytest")
    )
    assert step["env"]["TESTS"] == "${{ inputs.tests }}"
    assert "${{" not in step["run"]  # nothing from the dispatch form is spliced into the script
    assert '"${selected[@]}"' in step["run"]
    assert step["shell"] == "bash"  # the same script on Windows runners
