import threading
import time

import httpx

from singsong import __version__
from singsong.lrclib import (
    DEFAULT_APP_ID,
    LRCLIB_APP_ID_ENV,
    REGISTERED_PER_MINUTE,
    LrclibGate,
    USER_AGENT,
    client_headers,
    is_throttled,
)


def test_client_headers_identify_the_app_and_registered_client_id(monkeypatch):
    monkeypatch.delenv(LRCLIB_APP_ID_ENV, raising=False)
    headers = client_headers()
    assert headers["User-Agent"] == USER_AGENT
    assert USER_AGENT.startswith(f"SingSong/{__version__}")
    assert "https://github.com/DouglasHalse/singsong" in USER_AGENT
    assert headers["Lrclib-App-Id"] == DEFAULT_APP_ID

    assert client_headers(" my-app-id ")["Lrclib-App-Id"] == "my-app-id"
    assert "Lrclib-App-Id" not in client_headers("")
    monkeypatch.setenv(LRCLIB_APP_ID_ENV, "env-app-id")
    assert client_headers()["Lrclib-App-Id"] == "env-app-id"


def test_gate_uses_the_registered_client_id_and_spaces_requests(monkeypatch):
    monkeypatch.delenv(LRCLIB_APP_ID_ENV, raising=False)
    headers = []
    calls = []

    def handler(request):
        headers.append(request.headers.get("lrclib-app-id"))
        calls.append(time.monotonic())
        return httpx.Response(200, json=[])

    gate = LrclibGate(
        httpx.Client(transport=httpx.MockTransport(handler), headers=client_headers()),
        burst=5,
        max_attempts=1,
    )
    assert gate.app_id == DEFAULT_APP_ID
    assert gate._per_minute == REGISTERED_PER_MINUTE
    gate.get("https://lrclib.net/api/get")
    gate.get("https://lrclib.net/api/get")
    assert headers == [DEFAULT_APP_ID, DEFAULT_APP_ID]
    assert calls[1] - calls[0] >= 0.15  # default 0.2 s spacing between request starts


def test_is_throttled_covers_none_and_provider_statuses():
    assert is_throttled(None) is True
    assert is_throttled(httpx.Response(429)) is True
    assert is_throttled(httpx.Response(503)) is True
    assert is_throttled(httpx.Response(200)) is False
    assert is_throttled(httpx.Response(404)) is False


def test_gate_paces_requests_to_the_bucket_rate():
    calls = []

    def handler(request):
        calls.append(time.monotonic())
        return httpx.Response(200, json=[])

    gate = LrclibGate(
        httpx.Client(transport=httpx.MockTransport(handler)),
        burst=1,
        per_minute=600,  # ten per second
        max_attempts=1,
    )
    start = time.monotonic()
    assert gate.get("https://lrclib.net/api/get", {"a": 1}).status_code == 200
    assert gate.get("https://lrclib.net/api/get", {"a": 2}).status_code == 200
    elapsed = time.monotonic() - start
    assert len(calls) == 2
    assert elapsed >= 0.08


def test_gate_priority_waiters_get_the_next_token_first():
    def handler(request):
        return httpx.Response(200, json=[])

    gate = LrclibGate(
        httpx.Client(transport=httpx.MockTransport(handler)),
        burst=1,
        per_minute=600,
        max_attempts=1,
    )
    gate.get("https://lrclib.net/api/get")  # drain the single burst token
    order = []

    def normal():
        gate.get("https://lrclib.net/api/get")
        order.append("normal")

    def priority():
        gate.get("https://lrclib.net/api/get", priority=True)
        order.append("priority")

    t_normal = threading.Thread(target=normal)
    t_normal.start()
    time.sleep(0.02)
    t_priority = threading.Thread(target=priority)
    t_priority.start()
    t_normal.join(timeout=3)
    t_priority.join(timeout=3)
    assert order == ["priority", "normal"]


def test_gate_honors_retry_after_and_retries_the_request():
    calls = []

    def handler(request):
        calls.append(request)
        if len(calls) == 1:
            return httpx.Response(429, headers={"Retry-After": "0"}, json={})
        return httpx.Response(200, json=[])

    gate = LrclibGate(
        httpx.Client(transport=httpx.MockTransport(handler)),
        burst=5,
        per_minute=6000,
        max_attempts=2,
    )
    start = time.monotonic()
    response = gate.get("https://lrclib.net/api/get")
    elapsed = time.monotonic() - start
    assert len(calls) == 2
    assert response.status_code == 200
    assert elapsed >= 0.15  # the 0.2 s minimum pause, minus scheduler slack


def test_gate_returns_the_429_when_retries_are_exhausted():
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(429, headers={"Retry-After": "0"})

    gate = LrclibGate(
        httpx.Client(transport=httpx.MockTransport(handler)),
        burst=5,
        per_minute=6000,
        max_attempts=2,
    )
    response = gate.get("https://lrclib.net/api/get")
    assert response.status_code == 429
    assert is_throttled(response)
    assert len(calls) == 2
    assert gate.paused_for() > 0


def test_gate_skips_requests_while_a_pause_is_longer_than_the_deadline():
    def handler(request):
        raise AssertionError("must not send a request during the pause")

    gate = LrclibGate(
        httpx.Client(transport=httpx.MockTransport(handler)),
        burst=5,
        per_minute=6000,
    )
    gate._note_throttled(httpx.Response(429, headers={"Retry-After": "30"}))
    start = time.monotonic()
    assert gate.get("https://lrclib.net/api/get", deadline=time.monotonic() + 0.05) is None
    assert time.monotonic() - start < 1.0
