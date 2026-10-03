"""0022 A1/A2: the shared retry helper, pacer and classifiers. Nothing here sleeps for real."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from email.utils import format_datetime
from functools import partial
from itertools import pairwise
from random import Random

import httpx
import pytest

from sobres.data.ratelimit import (
    Pacer,
    RetryExhausted,
    RetryPolicy,
    Throttled,
    call_with_retry,
    classify_http,
    classify_yfinance,
)

NO_JITTER = RetryPolicy(jitter="none")


class FakeClock:
    def __init__(self) -> None:
        self.now = 1000.0
        self.slept: list[float] = []

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        self.now += seconds


def _always(reason: str = "429", retry_after: float | None = None):
    return lambda obj: Throttled(reason, retry_after) if isinstance(obj, Exception) else None


def _run_failing(policy: RetryPolicy, clock: FakeClock, retry_after: float | None = None):
    def boom() -> None:
        raise RuntimeError("throttled")

    with pytest.raises(RetryExhausted) as info:
        call_with_retry(
            boom,
            provider="p",
            policy=policy,
            classify=_always(retry_after=retry_after),
            sleep=clock.sleep,
            rng=Random(1),
        )
    return info.value


def test_delay_grows_1_2_4_8_16_capped_at_60() -> None:
    clock = FakeClock()
    err = _run_failing(RetryPolicy(attempts=6, jitter="none"), clock)
    assert clock.slept == [1, 2, 4, 8, 16]
    assert err.attempts == 6
    assert RetryPolicy(attempts=8, jitter="none").schedule()[-2:] == [32, 60]
    # PR1: five attempts wait four times; a cap of 5 s clips the third and fourth waits.
    clock = FakeClock()
    _run_failing(NO_JITTER, clock)
    assert clock.slept == [1, 2, 4, 8]
    clock = FakeClock()
    _run_failing(RetryPolicy(cap_s=5, jitter="none"), clock)
    assert clock.slept == [1, 2, 4, 5]


def test_full_jitter_stays_inside_bounds() -> None:
    policy = RetryPolicy()
    a = [policy.delay(3, retry_after=None, rng=Random(1)) for _ in range(1)]
    assert all(0.0 <= d <= 4.0 for d in a)
    rng = Random(7)
    seq_a = [policy.delay(n, retry_after=None, rng=rng) for n in (1, 2, 3, 4)]
    rng = Random(8)
    seq_b = [policy.delay(n, retry_after=None, rng=rng) for n in (1, 2, 3, 4)]
    assert seq_a != seq_b
    for n, d in zip((1, 2, 3, 4), seq_a, strict=True):
        assert 0.0 <= d <= min(60.0, 2 ** (n - 1))


def test_retry_after_seconds_and_http_date_win_over_computed_delay() -> None:
    clock = FakeClock()
    _run_failing(NO_JITTER, clock, retry_after=7)
    assert all(w >= 7 for w in clock.slept)
    # longer than the cap still wins
    clock = FakeClock()
    _run_failing(RetryPolicy(attempts=2, cap_s=5, jitter="none"), clock, retry_after=90)
    assert clock.slept == [90]
    # HTTP-date form, seven seconds ahead of the injected clock
    now = datetime(2026, 9, 29, 12, 0, 0, tzinfo=UTC)
    response = httpx.Response(
        429, headers={"Retry-After": format_datetime(now + timedelta(seconds=7), usegmt=True)}
    )
    throttled = classify_http(response, now=now)
    assert throttled is not None
    assert throttled.retry_after_s == pytest.approx(7.0)


def test_gives_up_after_n_attempts_and_reports_total_wait() -> None:
    clock = FakeClock()
    err = _run_failing(NO_JITTER, clock)
    assert err.attempts == 5
    assert err.waited_s == 15
    assert err.provider == "p"


def test_non_throttle_failures_are_not_retried() -> None:
    calls: list[int] = []

    def bad() -> None:
        calls.append(1)
        raise KeyError("unknown symbol")

    with pytest.raises(KeyError):
        call_with_retry(
            bad,
            provider="p",
            policy=NO_JITTER,
            classify=classify_yfinance,
            sleep=lambda s: pytest.fail("must not sleep"),
        )
    assert len(calls) == 1
    ok = httpx.Response(400)
    assert (
        call_with_retry(
            lambda: ok, provider="p", policy=NO_JITTER, classify=classify_http, sleep=lambda s: None
        )
        is ok
    )


def test_on_attempt_fires_once_per_try() -> None:
    seen: list[int] = []
    responses = iter([httpx.Response(429), httpx.Response(429), httpx.Response(200)])
    result = call_with_retry(
        lambda: next(responses),
        provider="p",
        policy=NO_JITTER,
        classify=classify_http,
        sleep=lambda s: None,
        on_attempt=seen.append,
    )
    assert result.status_code == 200
    assert seen == [1, 2, 3]


def test_fifty_paced_calls_never_exceed_the_rate() -> None:
    clock = FakeClock()
    pacer = Pacer(0.5, clock=clock, sleep=clock.sleep, provider="yfinance")
    stamps: list[float] = []
    waits: list[float] = []
    for _ in range(50):
        waits.append(pacer.wait())
        stamps.append(clock.now)
    assert waits[0] == 0
    assert all(b - a >= 0.5 - 1e-9 for a, b in pairwise(stamps))
    assert sum(waits) <= 24.5 + 1e-9


def test_first_call_never_waits() -> None:
    clock = FakeClock()
    assert Pacer(5.0, clock=clock, sleep=clock.sleep).wait() == 0
    assert clock.slept == []


def test_http_classifier_names_429_and_5xx_only() -> None:
    for status in (429, 500, 502, 503, 504):
        assert classify_http(httpx.Response(status)) == Throttled(str(status), None)
    for status in (200, 400, 401, 403, 404):
        assert classify_http(httpx.Response(status)) is None
    assert classify_http(RuntimeError("x")) is None


def test_yfinance_classifier_accepts_the_exception_class_or_its_text() -> None:
    class YFRateLimitError(Exception):
        pass

    assert classify_yfinance(YFRateLimitError("x")) == Throttled("YFRateLimitError")
    assert classify_yfinance(RuntimeError("Too Many Requests. Rate limited.")) is not None
    assert classify_yfinance(RuntimeError("HTTP Error 429")) is not None
    assert classify_yfinance(KeyError("symbol not found")) is None
    assert classify_yfinance("not an exception") is None


def test_partial_classifier_binds_the_clock() -> None:
    now = datetime(2026, 9, 29, tzinfo=UTC)
    classify = partial(classify_http, now=now)
    assert classify(httpx.Response(503, headers={"Retry-After": "3"})) == Throttled("503", 3.0)


# --- timeouts are throttles (0027) -------------------------------------------------------


class Timeout(Exception):  # noqa: N818 - curl_cffi's class name; the classifier keys on it
    """Stands in for ``curl_cffi.requests.exceptions.Timeout``."""


def _wrapped(inner: Exception) -> Exception:
    """An adapter's ProviderError raised ``from`` the vendor exception, as the live code does."""
    from sobres.core.errors import ProviderError

    try:
        try:
            raise inner
        except Exception as exc:
            raise ProviderError(f"{type(exc).__name__}: {exc}", provider="p") from exc
    except ProviderError as wrapped:
        return wrapped


def test_rt1_a_timeout_is_retried_on_the_backoff_schedule_then_exhausted() -> None:
    """Scenario: RT1 A timeout is retried like a throttle."""
    curl = Timeout(
        "Failed to perform, curl: (28) Operation timed out after 299093 milliseconds "
        "with 0 bytes received"
    )
    cases = [
        (classify_http, httpx.ReadTimeout("timed out")),
        (classify_http, httpx.ConnectTimeout("timed out")),
        (classify_http, _wrapped(httpx.ReadTimeout("timed out"))),
        (classify_yfinance, curl),
        (classify_yfinance, _wrapped(curl)),
    ]
    for classify, error in cases:
        clock = FakeClock()

        def boom(error: Exception = error) -> None:
            raise error

        with pytest.raises(RetryExhausted) as info:
            call_with_retry(
                boom, provider="p", policy=NO_JITTER, classify=classify, sleep=clock.sleep
            )
        assert clock.slept == [1, 2, 4, 8], error
        assert info.value.attempts == 5 and info.value.waited_s == 15
        assert info.value.last.reason.startswith("timeout"), info.value.last


def test_rt1_every_timeout_shape_is_named_and_other_failures_are_not() -> None:
    """Scenario: RT1 A timeout is retried like a throttle (classifier half)."""
    import requests

    for error in (
        httpx.ReadTimeout("x"),
        httpx.ConnectTimeout("x"),
        httpx.PoolTimeout("x"),
        requests.exceptions.ReadTimeout("x"),
        requests.exceptions.ConnectTimeout("x"),
        TimeoutError("x"),
        Timeout("curl: (28) Operation timed out"),
        RuntimeError("Failed to perform, curl: (28) Operation timed out after 30001 ms"),
    ):
        for classify in (classify_http, classify_yfinance):
            got = classify(error)
            assert got is not None and got.reason.startswith("timeout"), (classify, error)
    for error in (httpx.ConnectError("refused"), KeyError("AAPL"), ValueError("bad")):
        assert classify_http(error) is None and classify_yfinance(error) is None


def test_rt2_the_yfinance_classifier_needs_a_status_not_a_bare_429() -> None:
    """Scenario: RT2 A 429 inside an id is not a throttle."""
    for text in (
        "HTTP Error 429: Too Many Requests",
        "429 Client Error: Too Many Requests for url: https://query1.finance.yahoo.com/x",
        "status code 429",
        "Too Many Requests. Rate limited. Try after a while.",
    ):
        assert classify_yfinance(RuntimeError(text)) is not None, text
    for text in (
        "request id a1b429c failed: symbol not found",
        "No data found for ticker, request 4291 (period=1y)",
        "quote 10429 has no bid",
        "$429.10 is outside the band",
    ):
        assert classify_yfinance(RuntimeError(text)) is None, text
