"""Shared LRCLIB client: one request budget for prep lookups and search-result probes.

LRCLIB rate-limits per IP (about 90 req/min for an identified client, about 180 with a
registered client-side app id) and expects ``Retry-After`` to be honoured. Every LRCLIB
request in the app goes through one :class:`LrclibGate` so a burst of search probes can
never consume the budget a queued song's lyrics lookup needs: priority waiters are served
first, and a 429 pauses the whole gate until the advertised wait has passed.
"""

from __future__ import annotations

import logging
import os
import random
import threading
import time
from typing import Callable

import httpx

from . import __version__

logger = logging.getLogger(__name__)

LRCLIB_GET_URL = "https://lrclib.net/api/get"
LRCLIB_SEARCH_URL = "https://lrclib.net/api/search"
LRCLIB_V2_SEARCH_URL = "https://lrclib.net/api/v2/search"
LRCLIB_APP_ID_HEADER = "Lrclib-App-Id"
LRCLIB_APP_ID_ENV = "SINGSONG_LRCLIB_APP_ID"
# Registered client-side application id for SingSong (lrclib.net/developers). Client-side
# app ids are public identifiers meant to ship inside the client; they lift the per-IP
# allowance to about 180 req/min. Override with SINGSONG_LRCLIB_APP_ID for your own
# registration, or pass app_id="" to send no id.
DEFAULT_APP_ID = "u69TRzM8r1DkgF_hRjc5U6fdJVtd2TMPWezqj_AL9r8"

USER_AGENT = f"SingSong/{__version__} (https://github.com/DouglasHalse/singsong)"

# LRCLIB answers 429 when the allowance is spent and 503 when it is briefly overloaded;
# both carry Retry-After and mean "try again", never "no lyrics".
THROTTLE_STATUSES = frozenset({429, 503})

# Pace below the documented allowance so ordinary bursts (a cold search page is 8 probes)
# and a queued song's lookup fit comfortably. Identified: ~90/min; with a registered
# client-side app id: ~180/min.
IDENTIFIED_PER_MINUTE = 70.0
REGISTERED_PER_MINUTE = 150.0
DEFAULT_BURST = 10.0
DEFAULT_MAX_ATTEMPTS = 2
DEFAULT_RETRY_AFTER_SEC = 5.0
OVERLOADED_RETRY_AFTER_SEC = 1.0
MIN_PAUSE_SEC = 0.2
MAX_WAIT_SLICE_SEC = 0.25
# LRCLIB asks clients to send requests sequentially with a 200-500 ms gap between them;
# the token bucket alone lets a cold search page fire its probes all at once.
DEFAULT_MIN_INTERVAL_SEC = 0.2


def client_headers(app_id: str | None = None) -> dict[str, str]:
    headers = {"User-Agent": USER_AGENT}
    if app_id is None:
        resolved = os.environ.get(LRCLIB_APP_ID_ENV, "").strip() or DEFAULT_APP_ID
    else:
        resolved = app_id.strip()
    if resolved:
        headers[LRCLIB_APP_ID_HEADER] = resolved
    return headers


def is_throttled(response: httpx.Response | None) -> bool:
    return response is None or response.status_code in THROTTLE_STATUSES


def _retry_after_seconds(response: httpx.Response) -> float:
    default = (
        OVERLOADED_RETRY_AFTER_SEC
        if response.status_code == 503
        else DEFAULT_RETRY_AFTER_SEC
    )
    raw = response.headers.get("retry-after")
    if raw is None:
        return default
    try:
        value = float(raw.strip())
    except ValueError:
        return default
    if value != value or value < 0:  # NaN or negative
        return default
    return value


class LrclibGate:
    """Thread-safe token bucket with priority waiters and a shared Retry-After pause."""

    def __init__(
        self,
        client: httpx.Client | None = None,
        *,
        app_id: str | None = None,
        per_minute: float | None = None,
        burst: float = DEFAULT_BURST,
        max_attempts: int = DEFAULT_MAX_ATTEMPTS,
        min_interval_sec: float = DEFAULT_MIN_INTERVAL_SEC,
        timeout: float = 8.0,
        clock: Callable[[], float] = time.monotonic,
        rng: random.Random | None = None,
    ) -> None:
        self._owns_client = client is None
        if app_id is None:
            resolved_app_id = os.environ.get(LRCLIB_APP_ID_ENV, "").strip() or DEFAULT_APP_ID
        else:
            resolved_app_id = app_id.strip()
        if client is None:
            client = httpx.Client(
                timeout=timeout,
                headers=client_headers(resolved_app_id),
                follow_redirects=True,
            )
        self._client = client
        self.app_id = resolved_app_id
        self._per_minute = float(
            per_minute
            if per_minute is not None
            else (REGISTERED_PER_MINUTE if resolved_app_id else IDENTIFIED_PER_MINUTE)
        )
        self._burst = float(burst)
        self._max_attempts = max(1, int(max_attempts))
        self._min_interval = max(0.0, float(min_interval_sec))
        self._clock = clock
        self._rng = rng or random.Random()
        self._refill_per_sec = self._per_minute / 60.0
        self._cond = threading.Condition()
        self._tokens = self._burst
        self._refilled_at = self._clock()
        self._paused_until = 0.0
        self._next_send_at = 0.0
        self._priority_waiters = 0

    def close(self) -> None:
        if self._owns_client:
            self._client.close()

    def paused_for(self) -> float:
        with self._cond:
            return max(0.0, self._paused_until - self._clock())

    def _refill(self, now: float) -> None:
        elapsed = max(0.0, now - self._refilled_at)
        self._tokens = min(self._burst, self._tokens + elapsed * self._refill_per_sec)
        self._refilled_at = now

    def _note_throttled(self, response: httpx.Response) -> float:
        pause = max(MIN_PAUSE_SEC, _retry_after_seconds(response)) * (
            1.0 + self._rng.uniform(0.0, 0.3)
        )
        with self._cond:
            until = self._clock() + pause
            if until > self._paused_until:
                self._paused_until = until
            self._cond.notify_all()
        logger.warning(
            "lrclib throttled status=%s; pausing %.1fs before the next request",
            response.status_code,
            pause,
        )
        return pause

    def _acquire(self, *, priority: bool, deadline: float | None) -> bool:
        with self._cond:
            if priority:
                self._priority_waiters += 1
            try:
                while True:
                    now = self._clock()
                    self._refill(now)
                    if now < self._paused_until:
                        remaining = self._paused_until - now
                        if deadline is not None and now + remaining > deadline:
                            return False
                        self._cond.wait(timeout=min(remaining, MAX_WAIT_SLICE_SEC))
                        continue
                    if self._tokens >= 1.0 and (priority or self._priority_waiters == 0):
                        if now < self._next_send_at:
                            wait = self._next_send_at - now
                            if deadline is not None and now + wait > deadline:
                                return False
                            self._cond.wait(timeout=min(wait, MAX_WAIT_SLICE_SEC))
                            continue
                        self._tokens -= 1.0
                        self._next_send_at = now + self._min_interval
                        return True
                    if deadline is not None and now >= deadline:
                        return False
                    if self._tokens >= 1.0:
                        wait = 0.02  # a priority waiter is ahead in line
                    else:
                        wait = (1.0 - self._tokens) / self._refill_per_sec
                        if not priority and self._priority_waiters:
                            wait = min(wait, 0.05)
                    if deadline is not None:
                        wait = min(wait, max(0.0, deadline - now))
                    self._cond.wait(timeout=max(0.01, min(wait, MAX_WAIT_SLICE_SEC)))
            finally:
                if priority:
                    self._priority_waiters -= 1
                    self._cond.notify_all()

    def get(
        self,
        url: str,
        params: dict | None = None,
        *,
        priority: bool = False,
        deadline: float | None = None,
    ) -> httpx.Response | None:
        """GET a LRCLIB URL inside the shared budget.

        ``None`` means no slot could be acquired before ``deadline`` (or the gate was
        paused for longer than that). A returned 429/503 means the limit was hit and the
        retry budget ran out. Both are "unknown" answers, never "no lyrics".
        """
        attempts = 0
        while True:
            if not self._acquire(priority=priority, deadline=deadline):
                return None
            response = self._client.get(url, params=params)
            if response.status_code in THROTTLE_STATUSES:
                self._note_throttled(response)
                attempts += 1
                if attempts < self._max_attempts:
                    continue
            return response
