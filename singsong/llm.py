"""Connection check for the OpenAI-compatible LLM configured in Setup."""

from __future__ import annotations

import time
from dataclasses import dataclass

import httpx

LLM_TEST_TIMEOUT_SEC = 30.0
LLM_TEST_MAX_TOKENS = 16


@dataclass(frozen=True)
class LlmConnectionResult:
    ok: bool
    message: str
    latency_ms: int | None = None

    def as_dict(self) -> dict:
        return {"ok": self.ok, "message": self.message, "latency_ms": self.latency_ms}


def check_llm_connection(
    base_url: str | None,
    model: str | None,
    *,
    api_key: str | None = None,
    disable_thinking: bool = False,
    timeout_sec: float = LLM_TEST_TIMEOUT_SEC,
    transport: httpx.BaseTransport | None = None,
) -> LlmConnectionResult:
    """Send a minimal chat completion to confirm the endpoint and model answer."""
    base_url = (base_url or "").strip().rstrip("/")
    model = (model or "").strip()
    if not base_url or not model:
        return LlmConnectionResult(
            ok=False,
            message="Enter both the LLM URL and model name, then test again.",
        )
    if not base_url.lower().startswith(("http://", "https://")):
        return LlmConnectionResult(
            ok=False,
            message="The LLM URL must start with http:// or https://.",
        )
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    payload: dict[str, object] = {
        "model": model,
        "temperature": 0,
        "max_tokens": LLM_TEST_MAX_TOKENS,
        "messages": [
            {"role": "system", "content": "You are a connectivity check. Reply with OK."},
            {"role": "user", "content": "Reply with OK."},
        ],
    }
    if disable_thinking:
        payload["chat_template_kwargs"] = {"enable_thinking": False}
    started = time.monotonic()
    try:
        with httpx.Client(timeout=timeout_sec, transport=transport) as client:
            response = client.post(
                f"{base_url}/chat/completions",
                json=payload,
                headers=headers,
                timeout=timeout_sec,
            )
    except httpx.TimeoutException:
        return LlmConnectionResult(
            ok=False,
            message=(
                f"No response within {timeout_sec:.0f} s. Check that the LLM server is "
                "running and the URL is right."
            ),
        )
    except httpx.HTTPError as exc:
        reason = str(exc).splitlines()[0][:160] if str(exc) else type(exc).__name__
        return LlmConnectionResult(
            ok=False,
            message=f"Could not reach the LLM at {base_url}: {reason}",
        )
    latency_ms = int(round((time.monotonic() - started) * 1000))
    if response.status_code >= 400:
        detail = " ".join(response.text.split())[:200]
        message = f"LLM returned HTTP {response.status_code}: {detail}"
        if response.status_code == 404:
            message += (
                " — check that the URL includes the API prefix "
                "(e.g. http://127.0.0.1:8081/v1)."
            )
        elif response.status_code in {401, 403}:
            message += " — check SINGSONG_LLM_API_KEY if the server needs a key."
        return LlmConnectionResult(ok=False, message=message, latency_ms=latency_ms)
    try:
        data = response.json()
        choices = data["choices"]
        if not isinstance(choices, list) or not choices:
            raise ValueError("no choices")
    except Exception:
        snippet = " ".join(response.text.split())[:160]
        return LlmConnectionResult(
            ok=False,
            message=(
                f"LLM answered HTTP {response.status_code}, but not with chat "
                f"completions choices: {snippet}"
            ),
            latency_ms=latency_ms,
        )
    return LlmConnectionResult(
        ok=True,
        message=f"Connection ready — {model} responded in {latency_ms / 1000:.1f} s.",
        latency_ms=latency_ms,
    )
