#!/usr/bin/env python3
"""Synthesize ``tests/fixtures/options/world.json``: a seeded options world for offline tests.

Four fictional tickers (three Information Technology, one Health Care), seven quarterly
earnings events each, and for every event the 16 sessions before its release: the
underlying close and a three-strike call chain on the first monthly expiry at least 14
days after the release. Prices are Black-Scholes (Black and Scholes 1973, r = 4%,
no dividend) on an implied volatility that ramps toward the release, plus a seeded
random walk for the underlying. One event per ticker is revised (a confirmed date one day
later than the estimate) so the point-in-time join has something to do.

None of it describes a market. The file says ``synthetic: true``; nothing here is a
recording of any vendor's data. Run: ``python scripts/synthesize_options_world.py``.
"""

from __future__ import annotations

import json
import math
import random
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from sobres.core.options.calendar import nyse_calendar, release_date, t_minus
from sobres.core.options.models import EarningsEventVersion

OUT = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "options" / "world.json"
NEW_YORK = ZoneInfo("America/New_York")
SEED = 20260928
RATE = 0.04
STEP = 5.0
TICKERS = {
    # ticker: (sector, market cap, first release, session, start price, ramp bias)
    "ALFA": ("Information Technology", 60e9, date(2025, 2, 5), "AMC", 100.0, 0.05),
    "BRVO": ("Information Technology", 45e9, date(2025, 2, 12), "BMO", 80.0, 0.02),
    "CHLI": ("Information Technology", 120e9, date(2025, 2, 19), "AMC", 150.0, -0.01),
    "DLTA": ("Health Care", 70e9, date(2025, 2, 8), "BMO", 60.0, 0.03),
}
QUARTERS = 7
LOOKBACK = 16
HISTORY_DAYS = 420


def _cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def bs_call(spot: float, strike: float, years: float, vol: float) -> tuple[float, float]:
    """Price and delta of a European call: ``S N(d1) - K e^{-rT} N(d2)``."""
    d1 = (math.log(spot / strike) + (RATE + 0.5 * vol * vol) * years) / (vol * math.sqrt(years))
    d2 = d1 - vol * math.sqrt(years)
    return spot * _cdf(d1) - strike * math.exp(-RATE * years) * _cdf(d2), _cdf(d1)


def third_friday_on_or_after(day: date) -> date:
    first = day.replace(day=1)
    friday = first + timedelta(days=(4 - first.weekday()) % 7 + 14)
    if friday >= day:
        return friday
    nxt = (first.replace(day=28) + timedelta(days=4)).replace(day=1)
    return nxt + timedelta(days=(4 - nxt.weekday()) % 7 + 14)


def main() -> None:
    rng = random.Random(SEED)
    calendar = nyse_calendar(range(2024, 2028))
    members, events, closes, quotes = [], [], {}, {}
    for ticker, (sector, cap, first, session, start, bias) in TICKERS.items():
        members.append(
            {
                "security_id": ticker,
                "sector": sector,
                "market_cap": cap,
                "exchange": "NMS",  # every synthetic name is Nasdaq-listed (0026)
                "us_listed": True,
            }
        )
        release_dates = []
        for q in range(QUARTERS):
            month = first.month + 3 * q
            release_dates.append(
                first.replace(year=first.year + (month - 1) // 12, month=(month - 1) % 12 + 1)
            )
        # underlying: seeded random walk over every session in range
        cursor = release_dates[0] - timedelta(days=HISTORY_DAYS)
        end = release_dates[-1]
        price, series = start, {}
        while cursor <= end:
            if calendar.is_session(cursor):
                price *= math.exp(rng.gauss(0.0004, 0.012))
                series[cursor] = round(price, 2)
            cursor += timedelta(days=1)
        closes[ticker] = [[d.isoformat(), c] for d, c in series.items()]
        quotes[ticker] = {}
        for q, planned in enumerate(release_dates):
            while not calendar.is_session(planned):
                planned += timedelta(days=1)
            confirmed = planned + timedelta(days=1) if q == 3 else planned
            while not calendar.is_session(confirmed):
                confirmed += timedelta(days=1)
            hour = time(16, 30) if session == "AMC" else time(7, 0)

            def stamp(day: date, at: time = hour) -> datetime:
                return datetime.combine(day, at, tzinfo=NEW_YORK).astimezone(UTC)

            base = dict(
                security_id=ticker,
                fiscal_quarter=f"{planned.year}Q{(planned.month - 1) // 3 + 1}",
                session=session,
                source_url=f"https://example.test/{ticker.lower()}/ir",
                time_uncertain=False,
            )
            avail1 = datetime.combine(planned - timedelta(days=60), time(9), tzinfo=UTC)
            avail2 = datetime.combine(planned - timedelta(days=30), time(9), tzinfo=UTC)
            events.append(
                dict(
                    base, version=1, release_at=stamp(planned).isoformat(), status="estimated",
                    published_at=avail1.isoformat(), observed_at=avail1.isoformat(),
                    available_at=avail1.isoformat(),
                )
            )  # fmt: skip
            events.append(
                dict(
                    base, version=2, release_at=stamp(confirmed).isoformat(), status="confirmed",
                    published_at=avail2.isoformat(), observed_at=avail2.isoformat(),
                    available_at=avail2.isoformat(),
                )
            )  # fmt: skip
            version = EarningsEventVersion(
                ticker, "x", 2, stamp(confirmed), session, "confirmed",  # type: ignore[arg-type]
                "", avail2, avail2, avail2,
            )  # fmt: skip
            released = release_date(version)
            expiry = third_friday_on_or_after(released + timedelta(days=14))
            sessions = [t_minus(calendar, version, k) for k in range(LOOKBACK, 0, -1)]
            centre = round(series[sessions[0]] / STEP) * STEP
            strikes = [centre - STEP, centre, centre + STEP]
            ramp = 0.06 + bias + rng.uniform(-0.05, 0.08)
            for s in sessions:
                left = sum(1 for d in sessions if d > s) + 1  # sessions to the release
                vol = 0.32 + ramp * (1.0 - left / (LOOKBACK + 1)) + rng.uniform(-0.004, 0.004)
                spot = series[s]
                rows = []
                for k in strikes:
                    years = (expiry - s).days / 365.0
                    mid, delta = bs_call(spot, k, years, vol)
                    half = min(0.02, max(0.01, 0.003 * mid))
                    bid = max(0.05, round(mid - half, 2))
                    ask = round(max(mid + half, bid + 0.01), 2)
                    cid = f"{ticker}{expiry:%y%m%d}C{int(k * 1000):08d}"
                    rows.append(
                        [cid, expiry.isoformat(), "C", k, bid, ask, rng.randint(8, 60),
                         rng.randint(8, 60), round(delta, 4), round(vol, 4)]
                    )  # fmt: skip
                quotes[ticker][s.isoformat()] = rows
    doc = {
        "synthetic": True,
        "note": (
            "Synthetic options world for offline tests: seeded random-walk underlyings and "
            "Black-Scholes call quotes. It describes no real market and no vendor's data."
        ),
        "seed": SEED,
        "members": members,
        "events": sorted(events, key=lambda e: (e["release_at"], e["security_id"], e["version"])),
        "closes": closes,
        "quotes": quotes,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(doc, separators=(",", ":"), sort_keys=True) + "\n", encoding="utf-8")
    print(f"wrote {OUT} ({OUT.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
