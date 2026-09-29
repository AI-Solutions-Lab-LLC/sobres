#!/usr/bin/env python3
"""Synthesize sector-ETF stand-ins under ``tests/fixtures/synthetic/yfinance/``.

``options hedge-sector`` ranks sector ETFs by beta to the technology proxy. The recording
environment has no history for the SPDR sector funds, so four stand-ins are built from
the six recorded tickers, over 2023-2024 only to keep the files small:

* XLK: equal-weight daily-rebalanced basket of AAPL, MSFT, NVDA, normalized to 100
* XLV: JNJ, normalized to 100
* XLE: XOM, normalized to 100
* XLB: GLD, normalized to 100

They are proxies, not recordings of those funds, and ``meta.json`` says so per ticker
(``synthetic: true``); the fixture source surfaces that as a provenance flag.
"""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1] / "tests" / "fixtures"
RECORDED = ROOT / "yfinance"
OUT = ROOT / "synthetic" / "yfinance"
BASE = 100.0
START, END = "2023-01-01", "2024-12-31"
PROXIES: dict[str, tuple[str, ...]] = {
    "XLK": ("AAPL", "MSFT", "NVDA"),
    "XLV": ("JNJ",),
    "XLE": ("XOM",),
    "XLB": ("GLD",),
}


def build(parts: tuple[str, ...]) -> pd.DataFrame:
    frames = {t: pd.read_csv(RECORDED / f"{t}.csv", index_col=0) for t in parts}
    common = None
    for frame in frames.values():
        common = frame.index if common is None else common.intersection(frame.index)
    assert common is not None
    keep = [i for i in common if START <= str(i)[:10] <= END]
    closes = pd.DataFrame({t: f.loc[keep, "Close"] for t, f in frames.items()})
    volumes = pd.DataFrame({t: f.loc[keep, "Volume"] for t, f in frames.items()})
    close = (closes / closes.iloc[0]).mean(axis=1) * BASE
    out = pd.DataFrame(
        {
            "Open": close,
            "High": close,
            "Low": close,
            "Close": close,
            "Adj Close": close,
            "Volume": volumes.sum(axis=1).astype("int64"),
        },
        index=keep,
    ).round(6)
    out.index.name = "Date"
    return out


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    meta_path = OUT / "meta.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    for name, parts in PROXIES.items():
        build(parts).to_csv(OUT / f"{name}.csv", lineterminator="\n")
        meta["tickers"][name] = {
            "currency": "USD",
            "exchangeName": "synthetic",
            "symbol": name,
            "synthetic": True,
            "note": f"stand-in built from {', '.join(parts)}; not a recording of {name}",
        }
    meta_path.write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {', '.join(PROXIES)} to {OUT}")


if __name__ == "__main__":
    main()
