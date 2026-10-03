"""Index constituents bundled with the package (0027).

``index_constituents.json`` beside this module lists the Nasdaq-100 and S&P 500 members as
of one date, taken from Wikipedia's constituent tables by
``scripts/refresh_index_constituents.py``. Nothing is fetched at run time: the file is the
membership, and its date travels with every result that used it. Membership is today's, not
point-in-time, so a replay over past windows misses names that left the index.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date
from functools import cache
from importlib.resources import files
from typing import Any

INDEXES: tuple[str, ...] = ("nasdaq100", "sp500", "all")
"""Values ``--index`` accepts; ``all`` applies no index filter."""


def canonical(ticker: str) -> str:
    """One spelling per listing: upper case, share class after a dot (``BRK-B`` is ``BRK.B``)."""
    return ticker.strip().upper().replace("-", ".").replace("/", ".")


@dataclass(frozen=True)
class IndexMembership:
    index: str
    name: str
    as_of: date
    source: str
    tickers: frozenset[str]
    """Canonical spellings (see ``canonical``)."""

    def contains(self, ticker: str) -> bool:
        return canonical(ticker) in self.tickers

    def note(self) -> str:
        if self.source == "synthetic":
            return f"index {self.index}: the synthetic world's {len(self.tickers)} names stand in"
        return (
            f"index {self.index}: {len(self.tickers)} {self.name} constituents as of "
            f"{self.as_of.isoformat()} ({self.source}); membership is as of that date, not "
            "point-in-time, so names that left the index earlier are not considered"
        )


@cache
def _document() -> dict[str, Any]:
    text = (files("sobres.data") / "index_constituents.json").read_text(encoding="utf-8")
    doc: dict[str, Any] = json.loads(text)
    return doc


def load_index(index: str) -> IndexMembership | None:
    """The bundled membership of ``index``; None for ``all``."""
    if index == "all":
        return None
    doc = _document()
    entry = doc["indexes"].get(index)
    if entry is None:
        raise ValueError(f"unknown index {index!r}; choose one of: {', '.join(INDEXES)}")
    return IndexMembership(
        index=index,
        name=str(entry["name"]),
        as_of=date.fromisoformat(str(doc["as_of"])),
        source=str(entry["source"]),
        tickers=frozenset(canonical(t) for t in entry["tickers"]),
    )
