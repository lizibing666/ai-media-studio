"""AI adapter configuration and chat parsing. No studio database is opened."""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from app.core.config import Settings
from app.services.ai_adapter import (
    AiNotConfiguredError,
    AiProviderError,
    AiResponseInvalidError,
    complete_chat,
    describe_ai,
)


def _settings(**overrides: str) -> Settings:
    values = {
        "ai_provider": "placeholder",
        "ai_api_base_url": "https://example.invalid/v1",
        "ai_api_key": "replace-with-local-secret",
        "ai_model": "replace-with-model-name",
    }
    values.update(overrides)
    return Settings(**values)


def test_placeholder_settings_are_not_configured() -> None:
    status = describe_ai(_settings())
    assert status.configured is False
    assert status.provider == ""
    assert status.model == ""
    with pytest.raises(AiNotConfiguredError):
        complete_chat(_settings(), system="sys", user="user")


def test_status_does_not_expose_key_or_base_url() -> None:
    status = describe_ai(
        _settings(
            ai_provider="dashscope",
            ai_api_base_url="https://example.invalid/v1",
            ai_api_key="secret-value-not-for-output",
            ai_model="qwen-plus",
        )
    )
    dumped = json.dumps(status.__dict__)
    assert "secret-value-not-for-output" not in dumped
    assert "example.invalid" not in dumped
    assert status.configured is False


class _Stub(BaseHTTPRequestHandler):
    last_authorization = ""
    last_body = b""
    response_code = 200
    response_body = json.dumps(
        {"choices": [{"message": {"content": "  脚本正文  "}}]},
        ensure_ascii=False,
    ).encode("utf-8")

    def do_POST(self) -> None:  # noqa: N802
        length = int(self.headers.get("Content-Length", "0"))
        type(self).last_authorization = self.headers.get("Authorization", "")
        type(self).last_body = self.rfile.read(length)
        self.send_response(type(self).response_code)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(type(self).response_body)

    def log_message(self, format: str, *args: object) -> None:
        return


@pytest.fixture
def stub_server():
    _Stub.last_authorization = ""
    _Stub.last_body = b""
    _Stub.response_code = 200
    _Stub.response_body = json.dumps(
        {"choices": [{"message": {"content": "  脚本正文  "}}]},
        ensure_ascii=False,
    ).encode("utf-8")
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Stub)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server
    finally:
        server.shutdown()
        thread.join(timeout=2)


def test_complete_chat_reads_stub_and_hides_key_from_errors(stub_server) -> None:
    host, port = stub_server.server_address
    settings = _settings(
        ai_provider="local-stub",
        ai_api_base_url=f"http://{host}:{port}/v1",
        ai_api_key="stub-secret",
        ai_model="stub-model",
    )
    text = complete_chat(settings, system="sys", user="user")
    assert text == "脚本正文"
    assert _Stub.last_authorization == "Bearer stub-secret"
    payload = json.loads(_Stub.last_body.decode("utf-8"))
    assert payload["model"] == "stub-model"
    assert payload["messages"][0]["content"] == "sys"
    assert "thinking" not in payload
    assert "reasoning_effort" not in payload

    _Stub.response_code = 401
    _Stub.response_body = b'{"error":"no"}'
    with pytest.raises(AiProviderError) as raised:
        complete_chat(settings, system="sys", user="user")
    assert "stub-secret" not in str(raised.value)

    _Stub.response_code = 200
    _Stub.response_body = b'{"choices":[{"message":{"content":"   "}}]}'
    with pytest.raises(AiResponseInvalidError):
        complete_chat(settings, system="sys", user="user")


def test_deepseek_request_disables_thinking_by_default(stub_server) -> None:
    host, port = stub_server.server_address
    settings = _settings(
        ai_provider="deepseek",
        ai_api_base_url=f"http://{host}:{port}/v1",
        ai_api_key="stub-secret",
        ai_model="deepseek-flash",
        ai_deepseek_thinking="disabled",
    )
    text = complete_chat(settings, system="sys", user="user")
    assert text == "脚本正文"
    payload = json.loads(_Stub.last_body.decode("utf-8"))
    assert payload["model"] == "deepseek-flash"
    assert payload["thinking"] == {"type": "disabled"}
    assert "reasoning_effort" not in payload
    assert "stub-secret" not in json.dumps(payload)


def test_deepseek_request_can_enable_thinking(stub_server) -> None:
    host, port = stub_server.server_address
    settings = _settings(
        ai_provider="DeepSeek",
        ai_api_base_url=f"http://{host}:{port}/v1",
        ai_api_key="stub-secret",
        ai_model="deepseek-flash",
        ai_deepseek_thinking="enabled",
    )
    complete_chat(settings, system="sys", user="user")
    payload = json.loads(_Stub.last_body.decode("utf-8"))
    assert payload["thinking"] == {"type": "enabled"}


def test_non_deepseek_request_omits_thinking_even_if_setting_enabled(stub_server) -> None:
    host, port = stub_server.server_address
    settings = _settings(
        ai_provider="dashscope",
        ai_api_base_url=f"http://{host}:{port}/v1",
        ai_api_key="stub-secret",
        ai_model="qwen-flash",
        ai_deepseek_thinking="enabled",
    )
    complete_chat(settings, system="sys", user="user")
    payload = json.loads(_Stub.last_body.decode("utf-8"))
    assert payload["model"] == "qwen-flash"
    assert "thinking" not in payload
    assert "reasoning_effort" not in payload


def test_invalid_deepseek_thinking_is_not_configured(stub_server) -> None:
    host, port = stub_server.server_address
    settings = _settings(
        ai_provider="deepseek",
        ai_api_base_url=f"http://{host}:{port}/v1",
        ai_api_key="stub-secret",
        ai_model="deepseek-flash",
        ai_deepseek_thinking="high",
    )
    assert describe_ai(settings).configured is False
    with pytest.raises(AiNotConfiguredError):
        complete_chat(settings, system="sys", user="user")
    assert _Stub.last_body == b""


def test_settings_default_disables_deepseek_thinking() -> None:
    assert Settings.model_fields["ai_deepseek_thinking"].default == "disabled"

