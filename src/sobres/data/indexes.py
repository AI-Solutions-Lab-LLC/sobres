"""Index constituents bundled with the package (0027, 0031).

``index_constituents.json`` beside this module lists the Nasdaq-100 and S&P 500 members as
of one date, taken from Wikipedia's constituent tables, and the ``nyse-nasdaq`` list (every
common stock with a primary NASDAQ or NYSE listing) from the Nasdaq Trader symbol directory,
both by ``scripts/refresh_index_constituents.py``. Nothing is fetched at run time: the file is
the membership, and its date travels with every result that used it. Membership is today's,
not point-in-time, so a replay over past windows misses names that left the index.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date
from functools import cache
from importlib.resources import files
from typing import Any

INDEXES: tuple[str, ...] = ("nasdaq100", "sp500", "nyse-nasdaq", "all")
"""Values ``--index`` accepts; ``all`` applies no index filter."""

NYSE_NASDAQ = "nyse-nasdaq"
SYMBOL_DIRECTORY = "https://www.nasdaqtrader.com/dynamic/SymDir/"
"""Where ``nasdaqlisted.txt`` and ``otherlisted.txt`` are published (keyless)."""
NYSE_CODE = "N"
"""``otherlisted.txt`` exchange code of the NYSE proper; American (A) and Arca (P) are out."""
SNAPSHOT_MAX_AGE_DAYS = 90
"""``sobres doctor`` warns when the ``nyse-nasdaq`` snapshot is older than this."""

_NOT_COMMON = re.compile(
    r"\b(warrants?|rights?|units?|preferred|notes?|debentures?|subordinated)\b|%",
    re.IGNORECASE,
)
"""Security names that are not common stock in the directory's naming convention."""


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
    """The bundled membership of ``index``; None for ``all``.

    An entry may carry its own ``as_of`` (the ``nyse-nasdaq`` snapshot is refreshed on its
    own schedule); otherwise the document's date applies.
    """
    if index == "all":
        return None
    doc = _document()
    entry = doc["indexes"].get(index)
    if entry is None:
        raise ValueError(f"unknown index {index!r}; choose one of: {', '.join(INDEXES)}")
    return IndexMembership(
        index=index,
        name=str(entry["name"]),
        as_of=date.fromisoformat(str(entry.get("as_of", doc["as_of"]))),
        source=str(entry["source"]),
        tickers=frozenset(canonical(t) for t in entry["tickers"]),
    )


def _rows(text: str) -> Iterator[dict[str, str]]:
    """Rows of a pipe-delimited symbol-directory file; the footer line is skipped."""
    lines = [line for line in text.splitlines() if line.strip()]
    if not lines:
        return
    header = lines[0].split("|")
    for line in lines[1:]:
        if line.startswith("File Creation Time"):
            continue
        yield dict(zip(header, line.split("|"), strict=False))


def _common_stock(name: str, symbol: str) -> bool:
    return not _NOT_COMMON.search(name) and "$" not in symbol


def nyse_nasdaq_members(nasdaqlisted: str, otherlisted: str) -> list[str]:
    """Common stocks with a primary NASDAQ or NYSE listing, from the symbol directory (0031 MX1).

    Kept: every ``nasdaqlisted.txt`` row and ``otherlisted.txt`` rows with exchange ``N``.
    Dropped: ETFs, test issues, and names the directory marks as warrants, rights, units,
    preferreds, notes or debentures (or a ``$`` preferred symbol, or a coupon ``%``).
    """
    found: set[str] = set()
    for row in _rows(nasdaqlisted):
        symbol = row.get("Symbol", "")
        if row.get("Test Issue") != "N" or row.get("ETF") != "N":
            continue
        if symbol and _common_stock(row.get("Security Name", ""), symbol):
            found.add(canonical(symbol))
    for row in _rows(otherlisted):
        symbol = row.get("ACT Symbol", "")
        if row.get("Exchange") != NYSE_CODE:
            continue
        if row.get("Test Issue") != "N" or row.get("ETF") != "N":
            continue
        if symbol and _common_stock(row.get("Security Name", ""), symbol):
            found.add(canonical(symbol))
    return sorted(found)


def snapshot_age_days(index: str, today: date) -> int | None:
    """Days since ``index``'s bundled snapshot; None for ``all``."""
    membership = load_index(index)
    return None if membership is None else (today - membership.as_of).days
