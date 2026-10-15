#!/usr/bin/env python3
"""Rewrite ``src/sobres/data/index_constituents.json`` from its public sources.

The Nasdaq-100 and S&P 500 come from Wikipedia's constituent tables; ``nyse-nasdaq`` (0031)
comes from the Nasdaq Trader symbol directory (``nasdaqlisted.txt`` and ``otherlisted.txt``).
Run by hand when an index rebalances (Nasdaq-100: each December plus ad-hoc swaps;
S&P 500: quarterly plus ad-hoc), or when ``sobres doctor`` says the ``nyse-nasdaq`` snapshot
is older than 90 days. Review the diff, and commit it with a CHANGELOG line. sobres never
fetches constituents at run time (0027): the file in the package is the membership, and its
``as_of`` date is printed with every run that uses it.

    python scripts/refresh_index_constituents.py                     # rewrite every index
    python scripts/refresh_index_constituents.py --only nyse-nasdaq  # just that one
    python scripts/refresh_index_constituents.py --check             # print counts only

Needs ``httpx``, ``pandas`` and ``lxml`` (the dev environment has all three).
"""

from __future__ import annotations

import argparse
import io
import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx
import pandas as pd

from sobres.data.indexes import NYSE_NASDAQ, SYMBOL_DIRECTORY, nyse_nasdaq_members

OUT = Path(__file__).resolve().parents[1] / "src" / "sobres" / "data" / "index_constituents.json"
USER_AGENT = "sobres-constituents-refresh/1.0 (https://github.com/AI-Solutions-Lab-LLC/sobres)"
API = "https://en.wikipedia.org/w/api.php"
SOURCES: dict[str, tuple[str, str, str, tuple[int, int]]] = {
    # index: (display name, Wikipedia page title, ticker column, plausible count range)
    "nasdaq100": ("Nasdaq-100", "List_of_NASDAQ-100_companies", "Ticker", (95, 105)),
    "sp500": ("S&P 500", "List_of_S&P_500_companies", "Symbol", (495, 510)),
}
NYSE_NASDAQ_RANGE = (4000, 8000)
"""A plausible count of NYSE and NASDAQ common stocks; outside it the directory changed shape."""


def _revision(client: httpx.Client, title: str) -> dict[str, object]:
    params = {
        "action": "query",
        "prop": "revisions",
        "titles": title,
        "rvprop": "ids|timestamp",
        "format": "json",
    }
    pages = client.get(API, params=params).raise_for_status().json()["query"]["pages"]
    rev: dict[str, object] = next(iter(pages.values()))["revisions"][0]
    return rev


def _tickers(client: httpx.Client, title: str, column: str) -> list[str]:
    html = client.get(f"https://en.wikipedia.org/wiki/{title}").raise_for_status().text
    for table in pd.read_html(io.StringIO(html)):
        if column in table.columns and len(table) > 90:
            return sorted({str(t).strip().upper() for t in table[column] if str(t).strip()})
    raise SystemExit(f"no constituents table with a {column!r} column on {title}")


def _wikipedia(client: httpx.Client, key: str) -> dict[str, object]:
    name, title, column, (low, high) = SOURCES[key]
    tickers = _tickers(client, title, column)
    if not low <= len(tickers) <= high:
        raise SystemExit(f"{name}: {len(tickers)} tickers, expected {low}..{high}")
    rev = _revision(client, title)
    return {
        "name": name,
        "source": f"https://en.wikipedia.org/wiki/{title}",
        "revision": rev["revid"],
        "revision_timestamp": rev["timestamp"],
        "tickers": tickers,
    }


def _nyse_nasdaq(client: httpx.Client) -> dict[str, object]:
    listed = client.get(SYMBOL_DIRECTORY + "nasdaqlisted.txt").raise_for_status().text
    other = client.get(SYMBOL_DIRECTORY + "otherlisted.txt").raise_for_status().text
    tickers = nyse_nasdaq_members(listed, other)
    low, high = NYSE_NASDAQ_RANGE
    if not low <= len(tickers) <= high:
        raise SystemExit(f"{NYSE_NASDAQ}: {len(tickers)} tickers, expected {low}..{high}")
    return {
        "name": "NYSE and NASDAQ common stocks",
        "source": SYMBOL_DIRECTORY + "{nasdaqlisted,otherlisted}.txt",
        "as_of": datetime.now(ZoneInfo("America/New_York")).date().isoformat(),
        "tickers": tickers,
    }


def build(only: str | None = None) -> dict[str, object]:
    """The new document; with ``only``, every other index is kept from the current file."""
    current = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {"indexes": {}}
    indexes: dict[str, object] = dict(current["indexes"])
    as_of = current.get("as_of")
    with httpx.Client(
        headers={"User-Agent": USER_AGENT}, timeout=30, follow_redirects=True
    ) as client:
        for key in SOURCES:
            if only in (None, key):
                indexes[key] = _wikipedia(client, key)
                as_of = datetime.now(UTC).date().isoformat()
        if only in (None, NYSE_NASDAQ):
            indexes[NYSE_NASDAQ] = _nyse_nasdaq(client)
    return {"as_of": as_of, "indexes": indexes}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="print counts, write nothing")
    parser.add_argument(
        "--only", choices=[*SOURCES, NYSE_NASDAQ], help="refresh one index, keep the others"
    )
    args = parser.parse_args()
    doc = build(args.only)
    for key, entry in doc["indexes"].items():  # type: ignore[attr-defined]
        stamp = entry.get("revision") or entry.get("as_of")
        print(f"{key}: {len(entry['tickers'])} tickers ({stamp})")
    if not args.check:
        OUT.write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
        print(f"wrote {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
