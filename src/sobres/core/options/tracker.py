"""The Position Tracker's rules (0029): which paper positions are open, and their IVs.

Pure functions over values the adapter already fetched. The IVs reuse 0028's pricer:

- **IV at purchase** inverts the recorded entry price with Black-Scholes at the entry
  session ``E`` (spot = the underlying's close at ``E``, Act/252 time from ``E`` to expiry,
  the continuous risk-free rate on or before ``E``).
- **Target IV** adds the event's median prior ramp, in IV points, to the IV at purchase,
  as the scan report does for its Target IV (0028 design 6).
- **Current IV** inverts the contract's closing mid at the run date ``R`` the same way.

An ex-dividend date before expiry makes the European inversion wrong, so it gives no IV and
the reason ``Dividend`` (0028 SR24). Reasons use the scan report's vocabulary.

Black-Scholes and its inversion: Hull, *Options, Futures, and Other Derivatives*, 10th ed.,
ch. 15.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date

from sobres.core.options.features import RampHistory
from sobres.core.options.pricing import implied_vol
from sobres.core.options.scan_report import (
    INSUFFICIENT_HISTORY,
    INVALID_TARGET_IV,
    IV_UNAVAILABLE,
    DividendCheck,
)

_OCC = re.compile(
    r"^(?:O:)?(?P<root>[A-Z][A-Z.]*)(?P<yy>\d{2})(?P<mm>\d{2})(?P<dd>\d{2})"
    r"(?P<right>[CP])(?P<strike>\d{8})$"
)
STRIKE_SCALE = 1000
"""OCC symbols carry the strike in thousandths of a dollar, eight digits."""


@dataclass(frozen=True)
class HeldContract:
    """The listed contract a paper position names."""

    underlying: str
    expiry: date
    right: str
    strike: float


def parse_contract(contract_id: str) -> HeldContract | None:
    """An OCC option symbol (``ALFA261106C00100000``, optionally ``O:``-prefixed), or None.

    OCC symbology: root, expiry as YYMMDD, ``C``/``P``, and the strike times 1000 in eight
    digits (Options Clearing Corporation, *OCC Symbology*, 2010).
    """
    match = _OCC.match(contract_id.strip().upper())
    if match is None:
        return None
    try:
        expiry = date(2000 + int(match["yy"]), int(match["mm"]), int(match["dd"]))
    except ValueError:
        return None
    return HeldContract(match["root"], expiry, match["right"], int(match["strike"]) / STRIKE_SCALE)


def open_at(entry: date, state: str, exit_session: date | None, run: date) -> bool:
    """Open at ``run``: entered on or before it and not closed on or before it.

    A position past its exit deadline but not closed is still open (0018 EO8).
    """
    if entry > run:
        return False
    return not (state == "closed" and exit_session is not None and exit_session <= run)


@dataclass(frozen=True)
class PositionIvs:
    iv_at_purchase: float | None
    target_iv: float | None
    note: str | None = None


def purchase_ivs(
    *,
    entry_price: float,
    spot: float,
    strike: float,
    years: float,
    rate: float,
    dividend: DividendCheck,
    ramp: RampHistory | None,
) -> PositionIvs:
    """IV at purchase and Target IV for one position (0029 design 5)."""
    if dividend.reason is not None:
        return PositionIvs(None, None, dividend.reason)
    iv = implied_vol(entry_price, spot, strike, years, rate).value
    if iv is None:
        return PositionIvs(None, None, IV_UNAVAILABLE)
    if ramp is None or ramp.status != "ok" or ramp.median_ramp is None:
        return PositionIvs(iv, None, INSUFFICIENT_HISTORY)
    target = iv + ramp.median_ramp / 100.0
    if target <= 0:
        return PositionIvs(iv, None, INVALID_TARGET_IV)
    return PositionIvs(iv, target)


def current_iv(
    *,
    mid: float,
    spot: float,
    strike: float,
    years: float,
    rate: float,
    dividend: DividendCheck,
) -> tuple[float | None, str | None]:
    """The closing mid's IV at the run date, or the reason there is none."""
    if dividend.reason is not None:
        return None, dividend.reason
    iv = implied_vol(mid, spot, strike, years, rate).value
    return (iv, None) if iv is not None else (None, IV_UNAVAILABLE)


def tracker_sort_key(
    earnings: date | None, ticker: str, entry: date
) -> tuple[int, date, str, date]:
    """Earnings date, then ticker, then entry session; rows with no known event last."""
    return (earnings is None, earnings or date.max, ticker, entry)
