"""Decode retained normalized inputs; never consult a provider or the quote cache."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from sobres.core.backtest_lab import bracket_call as bc
from sobres.core.errors import UsageError


def bracket_event(raw: dict[str, Any]) -> bc.BracketEvent:
    event = dict(raw)
    for key in ("release", "reaction", "expiry"):
        if event.get(key) is not None:
            event[key] = date.fromisoformat(event[key])
    event["sessions"] = tuple(date.fromisoformat(d) for d in event["sessions"])
    for key in ("closes", "years"):
        event[key] = {date.fromisoformat(d): v for d, v in event[key].items()}
    legs = []
    for original in event["legs"]:
        leg = dict(original)
        quotes = {}
        for day, original_quote in leg["quotes"].items():
            quote = dict(original_quote)
            if quote.get("quoted_at") is not None:
                quote["quoted_at"] = datetime.fromisoformat(quote["quoted_at"])
            quotes[date.fromisoformat(day)] = bc.Quote(**quote)
        leg["quotes"] = quotes
        legs.append(bc.Leg(**leg))
    event["legs"] = tuple(legs)
    try:
        return bc.BracketEvent(**event)
    except (ValueError, TypeError) as exc:
        raise UsageError("unsupported backtest input snapshot") from exc
