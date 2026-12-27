import json

import httpx
import pytest

from singsong.llm import check_llm_connection


def run_probe(handler, **kwargs):
    return check_llm_connection(
        "http://127.0.0.1:8081/v1/",
        "Qwen4",
        transport=httpx.MockTransport(handler),
        **kwargs,
    )


def test_connection_ready_posts_a_minimal_chat_completion():
    seen = {}

    def handler(request):
        seen["url"] = str(request.url)
        seen["auth"] = request.headers.get("authorization")
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json={"choices": [{"message": {"content": "OK"}}]})

    result = run_probe(handler)
    assert result.ok is True
    assert seen["url"] == "http://127.0.0.1:8081/v1/chat/completions"
    assert seen["auth"] is None
    body = seen["body"]
    assert body["model"] == "Qwen4"
    assert body["max_tokens"] == 16
    assert body["messages"][-1] == {"role": "user", "content": "Reply with OK."}
    assert "chat_template_kwargs" not in body
    assert result.latency_ms is not None and result.latency_ms >= 0
    assert "Connection ready" in result.message and "Qwen4" in result.message
    assert result.as_dict() == {
        "ok": True,
        "message": result.message,
        "latency_ms": result.latency_ms,
    }


def test_api_key_and_disable_thinking_reach_the_request():
    seen = {}

    def handler(request):
        seen["auth"] = request.headers.get("authorization")
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json={"choices": [{"message": {"content": "OK"}}]})

    result = run_probe(handler, api_key="secret", disable_thinking=True)
    assert result.ok is True
    assert seen["auth"] == "Bearer secret"
    assert seen["body"]["chat_template_kwargs"] == {"enable_thinking": False}


@pytest.mark.parametrize(
    ("status", "detail", "phrase"),
    [
        (404, "model not found", "API prefix"),
        (401, "unauthorized", "SINGSONG_LLM_API_KEY"),
        (500, "boom", "HTTP 500: boom"),
    ],
)
def test_http_errors_report_status_detail_and_hint(status, detail, phrase):
    def handler(request):
        return httpx.Response(status, text=detail)

    result = run_probe(handler)
    assert result.ok is False
    assert f"HTTP {status}" in result.message
    assert detail in result.message
    assert phrase in result.message
    assert result.latency_ms is not None


def test_non_chat_ok_response_is_reported_as_a_failure():
    def handler(request):
        return httpx.Response(200, json={"status": "ok"})

    result = run_probe(handler)
    assert result.ok is False
    assert "not with chat completions choices" in result.message


def test_connect_error_reports_the_url():
    def handler(request):
        raise httpx.ConnectError("connection refused", request=request)

    result = run_probe(handler)
    assert result.ok is False
    assert "Could not reach the LLM at http://127.0.0.1:8081/v1" in result.message
    assert "connection refused" in result.message
    assert result.latency_ms is None


def test_timeout_reports_the_timeout_seconds():
    def handler(request):
        raise httpx.ReadTimeout("timed out", request=request)

    result = run_probe(handler, timeout_sec=5)
    assert result.ok is False
    assert "No response within 5 s" in result.message
    assert result.latency_ms is None


@pytest.mark.parametrize(
    ("base_url", "model"),
    [
        ("", "Qwen4"),
        (None, "Qwen4"),
        ("http://127.0.0.1:8081/v1", ""),
        ("http://127.0.0.1:8081/v1", None),
        ("   ", "  "),
    ],
)
def test_missing_pair_is_rejected_without_a_request(base_url, model):
    def handler(request):
        raise AssertionError("no request should be sent without a complete pair")

    result = check_llm_connection(base_url, model, transport=httpx.MockTransport(handler))
    assert result.ok is False
    assert "Enter both the LLM URL and model name" in result.message


@pytest.mark.parametrize("base_url", ["127.0.0.1:8081/v1", "ftp://127.0.0.1/v1", "/v1"])
def test_non_http_urls_are_rejected_without_a_request(base_url):
    def handler(request):
        raise AssertionError("no request should be sent for a non-http URL")

    result = check_llm_connection(base_url, "Qwen4", transport=httpx.MockTransport(handler))
    assert result.ok is False
    assert "must start with http:// or https://" in result.message
