"""Massive (formerly Polygon.io) credentials: one cheap request to confirm a key works.

The options and market-data adapter lands with 0018; this module holds only what
onboarding needs so the key can be stored and verified before then. The key travels
in an ``Authorization: Bearer`` header, never the query string, so it cannot reach a
URL, an access log or an error message.

Reference: https://massive.com/docs/rest/quickstart (authentication).
"""

from __future__ import annotations

import httpx

from sobres.settings import LiveResult

BASE_URL = "https://api.massive.com"
VALIDATION_PATH = "/v3/reference/tickers"
OBTAIN_URL = "https://massive.com/dashboard/keys"
TIMEOUT_S = 5.0


def validate_api_key(value: str, client: httpx.Client | None = None) -> LiveResult:
    """One reference-data request to confirm a key works. Never raises."""
    http = client or httpx.Client(timeout=TIMEOUT_S)
    try:
        response = http.get(
            f"{BASE_URL}{VALIDATION_PATH}",
            params={"limit": 1},
            headers={"Authorization": f"Bearer {value}"},
        )
    except httpx.HTTPError as exc:
        return LiveResult(False, f"could not reach Massive ({type(exc).__name__})")
    if response.status_code == 200:
        return LiveResult(True, "Massive accepted the key")
    return LiveResult(False, f"Massive rejected the key (HTTP {response.status_code})")


ENTITLEMENT_PROBES: tuple[tuple[str, str], ...] = (
    ("options reference", "/v3/reference/options/contracts"),
    ("options quotes", "/v3/quotes/O:SPY261218C00600000"),
    ("earnings calendar", "/benzinga/v1/earnings"),
    ("options intraday", "/v3/trades/O:SPY261218C00600000"),
)
"""``options intraday`` is the last-trade read ``quote_at`` falls back to (0031 MX17); its
NBBO half is the ``options quotes`` line."""


def probe_entitlements(value: str, client: httpx.Client | None = None) -> list[LiveResult]:
    """One ``limit=1`` read per dataset the options research needs. Never raises.

    A 403 means the key is valid and the plan lacks that dataset (OD10), so it is
    reported by dataset rather than as a bad key.
    """
    http = client or httpx.Client(timeout=TIMEOUT_S)
    results: list[LiveResult] = []
    for dataset, path in ENTITLEMENT_PROBES:
        try:
            response = http.get(
                f"{BASE_URL}{path}",
                params={"limit": 1},
                headers={"Authorization": f"Bearer {value}"},
            )
        except httpx.HTTPError as exc:
            results.append(
                LiveResult(False, f"{dataset}: could not reach Massive ({type(exc).__name__})")
            )
            continue
        code = response.status_code
        if code == 200:
            results.append(LiveResult(True, f"{dataset}: entitled"))
        elif code == 403:
            results.append(
                LiveResult(False, f"{dataset}: key is valid but the plan lacks this dataset")
            )
        elif code == 401:
            results.append(LiveResult(False, f"{dataset}: key rejected (HTTP 401)"))
        else:
            results.append(LiveResult(False, f"{dataset}: HTTP {code}"))
    return results
