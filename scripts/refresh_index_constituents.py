#!/usr/bin/env python3
"""Rewrite ``src/sobres/data/index_constituents.json`` from Wikipedia's constituent tables.

Run by hand when an index rebalances (Nasdaq-100: each December plus ad-hoc swaps;
S&P 500: quarterly plus ad-hoc), review the diff, and commit it with a CHANGELOG line.
sobres never fetches constituents at run time (0027): the file in the package is the
membership, and its ``as_of`` date is printed with every run that uses it.

    python scripts/refresh_index_constituents.py          # rewrite the file
    python scripts/refresh_index_constituents.py --check  # print counts, write nothing

Needs ``httpx``, ``pandas`` and ``lxml`` (the dev environment has all three).
"""

from __future__ import annotations

import argparse
import io
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pandas as pd

OUT = Path(__file__).resolve().parents[1] / "src" / "sobres" / "data" / "index_constituents.json"
USER_AGENT = "sobres-constituents-refresh/1.0 (https://github.com/AI-Solutions-Lab-LLC/sobres)"
API = "https://en.wikipedia.org/w/api.php"
SOURCES: dict[str, tuple[str, str, str, tuple[int, int]]] = {
    # index: (display name, Wikipedia page title, ticker column, plausible count range)
    "nasdaq100": ("Nasdaq-100", "List_of_NASDAQ-100_companies", "Ticker", (95, 105)),
    "sp500": ("S&P 500", "List_of_S&P_500_companies", "Symbol", (495, 510)),
}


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


def build() -> dict[str, object]:
    indexes: dict[str, object] = {}
    with httpx.Client(
        headers={"User-Agent": USER_AGENT}, timeout=30, follow_redirects=True
    ) as client:
        for key, (name, title, column, (low, high)) in SOURCES.items():
            tickers = _tickers(client, title, column)
            if not low <= len(tickers) <= high:
                raise SystemExit(f"{name}: {len(tickers)} tickers, expected {low}..{high}")
            rev = _revision(client, title)
            indexes[key] = {
                "name": name,
                "source": f"https://en.wikipedia.org/wiki/{title}",
                "revision": rev["revid"],
                "revision_timestamp": rev["timestamp"],
                "tickers": tickers,
            }
    return {"as_of": datetime.now(UTC).date().isoformat(), "indexes": indexes}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="print counts, write nothing")
    args = parser.parse_args()
    doc = build()
    for key, entry in doc["indexes"].items():  # type: ignore[attr-defined]
        print(f"{key}: {len(entry['tickers'])} tickers, revision {entry['revision']}")
    if not args.check:
        OUT.write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
        print(f"wrote {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
