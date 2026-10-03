"""The bundled index constituents (0027 IX3). The file is data, so these checks are about its
shape and dating, not about which companies an index holds on any given day."""

from __future__ import annotations

from datetime import date

import pytest

from sobres.data.indexes import INDEXES, canonical, load_index


def test_ix3_the_bundled_constituents_are_dated_and_sourced() -> None:
    """Scenario: IX3 Constituents are a dated file in the package."""
    ndx = load_index("nasdaq100")
    spx = load_index("sp500")
    assert ndx is not None and spx is not None
    assert 95 <= len(ndx.tickers) <= 105 and 495 <= len(spx.tickers) <= 510
    for idx in (ndx, spx):
        assert isinstance(idx.as_of, date) and idx.as_of <= date.today()
        assert idx.source.startswith("https://")
        assert idx.as_of.isoformat() in idx.note() and idx.name in idx.note()
    assert {"AAPL", "MSFT", "NVDA"} <= ndx.tickers and "JPM" not in ndx.tickers
    assert {"AAPL", "JPM", "BRK.B"} <= spx.tickers
    assert load_index("all") is None
    assert INDEXES == ("nasdaq100", "sp500", "all")


def test_ix3_membership_ignores_the_share_class_separator() -> None:
    """Yahoo writes BRK-B, Benzinga and the index lists BRK.B: the same listing."""
    spx = load_index("sp500")
    assert spx is not None
    assert spx.contains("BRK-B") and spx.contains("brk.b") and not spx.contains("BRK")
    assert canonical(" brk-b ") == "BRK.B"


def test_an_unknown_index_is_refused() -> None:
    with pytest.raises(ValueError, match="nasdaq100"):
        load_index("dow30")
