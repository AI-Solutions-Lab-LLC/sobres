"""One retry and pacing policy for every data provider (0022).

Adapters route each vendor call through ``call_with_retry``. A failure the adapter's
classifier names as a throttle (HTTP 429/5xx, the yfinance rate-limit error) or a timeout
(0027: Yahoo throttles by stalling the connection as well as by answering 429) is retried
after an exponential, jittered wait; anything else fails on the first attempt. ``Pacer``
keeps a minimum gap between calls to one provider. Both take injected ``sleep`` and
clock callables so tests never wait for real.

Jitter is the "full jitter" form (``uniform(0, delay)``), so parallel runs on one
machine do not retry in lockstep.
"""

from __future__ import annotations

import re
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from random import Random
from typing import Literal, TypeVar

import httpx

from sobres.core.errors import ProviderError
from sobres.observability import get_logger

T = TypeVar("T")
Sleep = Callable[[float], None]

THROTTLE_STATUSES = frozenset({429, 500, 502, 503, 504})
PACED_LOG_THRESHOLD_S = 0.25

# Timeouts by class name, so this module needs neither ``requests`` nor ``curl_cffi``:
# httpx ``ReadTimeout``/``ConnectTimeout``/``WriteTimeout``/``PoolTimeout``, requests
# ``Timeout``/``ReadTimeout``/``ConnectTimeout``, curl_cffi ``Timeout``, urllib3's
# ``ReadTimeoutError``/``ConnectTimeoutError`` and the builtin ``TimeoutError``.
TIMEOUT_NAMES = frozenset(
    {
        "Timeout",
        "TimeoutError",
        "ReadTimeout",
        "ConnectTimeout",
        "WriteTimeout",
        "PoolTimeout",
        "ReadTimeoutError",
        "ConnectTimeoutError",
    }
)
# curl error 28 (CURLE_OPERATION_TIMEDOUT), as curl_cffi words it inside yfinance's errors.
_CURL_TIMEOUT = re.compile(r"curl: \(28\)|operation timed out", re.IGNORECASE)
# A 429 only with a status around it: "HTTP Error 429", "status code 429", "429 Client
# Error". A bare "429" inside a request id or a price is not a throttle (0027 RT2).
_HTTP_429 = re.compile(
    r"\b(?:HTTP(?:\s+Error)?|status(?:\s+code)?|code)\s*[:=]?\s*429\b"
    r"|\b429\s+(?:Client\s+Error|Too\s+Many)",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class RetryPolicy:
    attempts: int = 5
    base_s: float = 1.0
    factor: float = 2.0
    cap_s: float = 60.0
    jitter: Literal["full", "none"] = "full"

    def delay(self, attempt: int, *, retry_after: float | None, rng: Random) -> float:
        """The wait after failure number ``attempt`` (1-based)."""
        computed = min(self.cap_s, self.base_s * self.factor ** (attempt - 1))
        if self.jitter == "full":
            computed = rng.uniform(0.0, computed)
        if retry_after is None:
            return computed
        return max(retry_after, computed) if retry_after <= self.cap_s else retry_after

    def schedule(self) -> list[float]:
        """The un-jittered waits between attempts, for ``doctor``."""
        return [
            min(self.cap_s, self.base_s * self.factor ** (n - 1)) for n in range(1, self.attempts)
        ]


@dataclass(frozen=True)
class Throttled:
    """What a classifier returns when a failure should be retried."""

    reason: str
    retry_after_s: float | None = None


Classifier = Callable[[object], Throttled | None]


class RetryExhausted(Exception):  # noqa: N818 - named for the condition, not "Error"
    def __init__(self, provider: str, attempts: int, waited_s: float, last: Throttled) -> None:
        super().__init__(f"{provider} throttled ({last.reason}) on all {attempts} attempts")
        self.provider = provider
        self.attempts = attempts
        self.waited_s = waited_s
        self.last = last


@dataclass
class Pacer:
    """Minimum interval between calls for one provider. Not thread-safe."""

    min_interval_s: float
    clock: Callable[[], float] = time.monotonic
    sleep: Sleep = time.sleep
    provider: str = ""
    _last: float | None = None
    _announced: bool = False

    def wait(self) -> float:
        """Sleep until the interval has passed; return the seconds slept."""
        slept = 0.0
        if self._last is not None and self.min_interval_s > 0:
            slept = max(0.0, self.min_interval_s - (self.clock() - self._last))
            if slept > 0:
                if slept > PACED_LOG_THRESHOLD_S and not self._announced:
                    self._announced = True
                    get_logger("sobres.data.ratelimit").warning(
                        "provider.paced",
                        provider=self.provider,
                        min_interval_ms=round(self.min_interval_s * 1000),
                    )
                self.sleep(slept)
        self._last = self.clock()
        return slept


def parse_retry_after(value: str | None, *, now: datetime | None = None) -> float | None:
    """Seconds from a ``Retry-After`` header (delta-seconds or HTTP date)."""
    if not value:
        return None
    try:
        return max(0.0, float(value))
    except ValueError:
        pass
    try:
        when = parsedate_to_datetime(value)
    except (TypeError, ValueError):
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=UTC)
    return max(0.0, (when - (now or datetime.now(UTC))).total_seconds())


def describe(throttle: Throttled) -> str:
    """``HTTP 429`` for a status, the timeout text as it stands otherwise."""
    return f"HTTP {throttle.reason}" if throttle.reason.isdigit() else throttle.reason


def timed_out(obj: object) -> Throttled | None:
    """Throttled when ``obj``, or an exception it was raised from, is a timeout (0027)."""
    link: BaseException | None = obj if isinstance(obj, BaseException) else None
    while link is not None:  # an adapter may have wrapped the vendor error
        name = type(link).__name__
        if (
            isinstance(link, httpx.TimeoutException | TimeoutError)
            or name in TIMEOUT_NAMES
            or _CURL_TIMEOUT.search(str(link))
        ):
            return Throttled(f"timeout ({name})")
        link = link.__cause__
    return None


def classify_http(obj: object, *, now: datetime | None = None) -> Throttled | None:
    """Throttled for HTTP 429 and 500/502/503/504 responses and for a timeout exception."""
    if isinstance(obj, BaseException):
        return timed_out(obj)
    if not isinstance(obj, httpx.Response) or obj.status_code not in THROTTLE_STATUSES:
        return None
    return Throttled(
        str(obj.status_code), parse_retry_after(obj.headers.get("Retry-After"), now=now)
    )


def classify_yfinance(obj: object) -> Throttled | None:
    """Throttled for ``YFRateLimitError``, an HTTP 429 in the text, or a timeout."""
    link: BaseException | None = obj if isinstance(obj, BaseException) else None
    while link is not None:  # an adapter may have wrapped the vendor error
        name = type(link).__name__
        text = str(link)
        if name == "YFRateLimitError" or "Too Many Requests" in text or _HTTP_429.search(text):
            return Throttled(name)
        link = link.__cause__
    return timed_out(obj)


def call_with_retry(
    fn: Callable[[], T],
    *,
    provider: str,
    policy: RetryPolicy,
    classify: Classifier,
    pacer: Pacer | None = None,
    sleep: Sleep = time.sleep,
    rng: Random | None = None,
    on_attempt: Callable[[int], None] | None = None,
) -> T:
    """Run ``fn``; on a throttle wait per ``policy`` and try again.

    After the last attempt raises ``RetryExhausted``. A result or exception the
    classifier does not name is returned or re-raised untouched.
    """
    rng = rng or Random()
    log = get_logger("sobres.data.ratelimit")
    waited = 0.0
    for attempt in range(1, policy.attempts + 1):
        if on_attempt is not None:
            on_attempt(attempt)
        if pacer is not None:
            pacer.wait()
        try:
            result = fn()
        except Exception as exc:
            throttle = classify(exc)
            if throttle is None:
                raise
        else:
            throttle = classify(result)
            if throttle is None:
                return result
        if attempt == policy.attempts:
            raise RetryExhausted(provider, attempt, waited, throttle)
        wait = policy.delay(attempt, retry_after=throttle.retry_after_s, rng=rng)
        log.warning(
            "provider.retry",
            provider=provider,
            attempt=attempt,
            attempts=policy.attempts,
            wait_s=round(wait, 3),
            reason=throttle.reason,
            retry_after_s=throttle.retry_after_s,
        )
        sleep(wait)
        waited += wait
    raise AssertionError("unreachable: attempts is at least 1")  # pragma: no cover


def http_get(
    get: Callable[[], httpx.Response],
    *,
    provider: str,
    what: str,
    policy: RetryPolicy | None = None,
    sleep: Sleep = time.sleep,
) -> httpx.Response:
    """``get()`` under the shared policy for the keyless adapters (FRED, ECB, Ken French, ...).

    A 429 or 5xx is retried; any other status comes back for the caller to translate as
    before. After the last attempt raises ``ProviderError`` naming the attempts and wait.
    """
    try:
        return call_with_retry(
            get,
            provider=provider,
            policy=policy or RetryPolicy(),
            classify=classify_http,
            sleep=sleep,
        )
    except RetryExhausted as exc:
        raise ProviderError(
            f"{what} throttled ({describe(exc.last)}) on {exc.attempts} attempts, "
            f"waited {exc.waited_s:.0f}s",
            provider=provider,
            hint="retry later, or raise provider_retry_attempts",
        ) from exc
