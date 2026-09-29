"""Documentation stays true: relative links resolve and named commands exist.

Scenario: OP8 The home page explains the shipped workflow and nothing more (the
``docs/INSTALLATION.md`` half: the install paths it names are the ones that ship).
"""

from __future__ import annotations

import re
from pathlib import Path

from typer.testing import CliRunner

from sobres.cli.main import app

REPO = Path(__file__).resolve().parents[2]
DOCS = [REPO / "README.md", REPO / "DATA.md", *sorted((REPO / "docs").glob("*.md"))]
LINK = re.compile(r"\]\(([^)\s]+)\)")
CLOUD_ERA = ("Cloud Run", "Firestore", "Firebase", "Google Cloud", "Terraform")


def _broken(doc: Path) -> list[str]:
    text = doc.read_text(encoding="utf-8")
    text = re.sub(r"```.*?```", "", text, flags=re.S)  # fenced code holds no links
    found = []
    for target in LINK.findall(text):
        if re.match(r"^(https?:|mailto:|#)", target):
            continue
        path, _, anchor = target.partition("#")
        resolved = (doc.parent / path).resolve()
        if not resolved.exists():
            found.append(f"{doc.relative_to(REPO).as_posix()} -> {target}")
        elif anchor and resolved.suffix == ".md":
            heads = re.findall(r"^#+\s+(.*)$", resolved.read_text(encoding="utf-8"), flags=re.M)
            slugs = {re.sub(r"[^a-z0-9 -]", "", h.lower()).strip().replace(" ", "-") for h in heads}
            if anchor not in slugs:
                found.append(f"{doc.relative_to(REPO).as_posix()} -> {target} (no such heading)")
    return found


def test_relative_links_in_the_docs_resolve() -> None:
    docs = [d for d in DOCS if d.exists()]
    assert docs
    broken = [b for d in docs for b in _broken(d)]
    assert broken == []


def test_install_guide_names_no_cloud_path_and_only_real_options_commands() -> None:
    text = (REPO / "docs" / "INSTALLATION.md").read_text(encoding="utf-8")
    for word in CLOUD_ERA:
        assert word not in text, word
    runner = CliRunner()
    named = set(re.findall(r"^sobres options ([a-z-]+)", text, flags=re.M))
    assert {"universe", "sweep", "scan", "publish", "promote", "position"} <= named
    for name in named:
        result = runner.invoke(app, ["options", name, "--help"])
        assert result.exit_code == 0, name
