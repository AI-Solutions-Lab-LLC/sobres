"""No sector is required by default (0030).

Scenarios: BH3 No technology default left.
"""

from __future__ import annotations

from pathlib import Path

SRC = Path(__file__).resolve().parents[2] / "src" / "sobres"
# Name tables, not defaults: the GICS list, the yfinance-to-GICS map, the sector-ETF map.
ALLOWED = {
    "core/options/universe.py",
    "data/universe.py",
    "cli/commands/options.py",
}
ALLOWED_LINES = {
    "cli/commands/options.py": '    "Information Technology": "XLK",',
}


def test_bh3_no_information_technology_default() -> None:
    """Scenario: BH3 No technology default left."""
    hits: list[str] = []
    for path in SRC.rglob("*.py"):
        rel = path.relative_to(SRC).as_posix()
        for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if "Information Technology" not in line:
                continue
            if rel not in ALLOWED:
                hits.append(f"{rel}:{n}: {line.strip()}")
            elif rel in ALLOWED_LINES and line != ALLOWED_LINES[rel]:
                hits.append(f"{rel}:{n}: {line.strip()}")
    assert not hits, "a technology default or requirement is back:\n" + "\n".join(hits)
