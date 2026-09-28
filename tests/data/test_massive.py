"""Massive key validation (0020).

Scenario: Massive key verified with one request.
"""

from __future__ import annotations

import httpx

from sobres.data.massive import BASE_URL, validate_api_key
from sobres.settings import get_setting

KEY = "SENTINEL-massive-key-0020"


def _client(status: int, seen: list[httpx.Request], exc: Exception | None = None) -> httpx.Client:
    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if exc is not None:
            raise exc
        return httpx.Response(status, json={"results": []})

    return httpx.Client(transport=httpx.MockTransport(handler))


def test_massive_key_is_sent_in_a_header_never_the_url() -> None:
    seen: list[httpx.Request] = []
    outcome = validate_api_key(KEY, client=_client(200, seen))
    assert outcome.ok and outcome.message == "Massive accepted the key"
    assert len(seen) == 1
    request = seen[0]
    assert str(request.url).startswith(BASE_URL + "/")
    assert request.headers["Authorization"] == f"Bearer {KEY}"
    assert KEY not in str(request.url)


def test_massive_rejection_and_outage_never_raise() -> None:
    for status in (401, 403, 429):
        outcome = validate_api_key(KEY, client=_client(status, []))
        assert not outcome.ok and f"HTTP {status}" in outcome.message
        assert KEY not in outcome.message
    down = validate_api_key(KEY, client=_client(200, [], exc=httpx.ConnectError("boom")))
    assert not down.ok and down.message == "could not reach Massive (ConnectError)"


def test_massive_setting_is_a_verifiable_secret() -> None:
    setting = get_setting("massive_api_key")
    assert setting.env == "SOBRES_MASSIVE_API_KEY"
    assert setting.secret and not setting.advanced
    assert setting.validate_live is not None
    assert "https://massive.com/dashboard/keys" in (setting.obtain or "")
