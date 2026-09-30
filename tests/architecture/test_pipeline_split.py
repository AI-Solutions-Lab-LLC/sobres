"""Tests run on pull requests; a merge to main only deploys (0024, issue #165)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

REPO = Path(__file__).resolve().parents[2]
WORKFLOWS = REPO / ".github" / "workflows"


def _load(name: str) -> dict[str, Any]:
    data = yaml.safe_load((WORKFLOWS / name).read_text(encoding="utf-8"))
    data["on"] = data.pop(True, data.get("on"))  # YAML reads a bare `on` as True
    return data  # type: ignore[no-any-return]


def test_ci_runs_only_on_pull_requests_and_dispatch() -> None:
    """Scenario: PS1 CI has no push or call trigger."""
    assert set(_load("ci.yml")["on"]) == {"pull_request", "workflow_dispatch"}


def test_codeql_does_not_run_on_push() -> None:
    """Scenario: PS1 CI has no push or call trigger."""
    assert "push" not in _load("codeql.yml")["on"]


def test_release_does_not_retest() -> None:
    """Scenario: PS2 No verify job."""
    release = _load("release.yml")
    assert "verify" not in release["jobs"]
    assert not any("ci.yml" in str(job.get("uses", "")) for job in release["jobs"].values())
    assert release["jobs"]["build"]["needs"] == "decide"


def test_docker_push_is_opt_in() -> None:
    """Scenario: PS3 Docker is opt-in."""
    condition = _load("release.yml")["jobs"]["docker"]["if"]
    assert "vars.PUBLISH_DOCKER == 'true'" in condition
    assert "needs.decide.outputs.publish == 'true'" in condition


def test_pages_audit_is_pull_request_only() -> None:
    """Scenario: PS4 No audit on main."""
    steps = _load("pages.yml")["jobs"]["build"]["steps"]
    audit = next(s for s in steps if "Lighthouse" in s.get("name", ""))
    assert audit["if"] == "github.event_name == 'pull_request'"


def test_releasing_doc_describes_the_split() -> None:
    """Scenario: PS5 Docs name the precondition."""
    text = (REPO / "docs" / "RELEASING.md").read_text(encoding="utf-8")
    assert "verify ──" not in text  # the diagram has no verify step
    assert "up to date" in text and "does not rerun CI" in text
    assert "PUBLISH_DOCKER" in (REPO / "docs" / "DEPLOYING.md").read_text(encoding="utf-8")
