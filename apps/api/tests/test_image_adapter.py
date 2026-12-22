"""Image adapter configuration and Seedream request parsing. No paid API is called."""

from __future__ import annotations

import base64
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from app.core.config import Settings
from app.services.image_adapter import (
    ImageDownloadError,
    ImageNotConfiguredError,
    ImageProviderError,
    ImageResponseInvalidError,
    describe_image,
    download_image,
    generate_image,
)

PNG = bytes.fromhex(
    "89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c489"
    "0000000a49444154789c63000100000500010d0a2db40000000049454e44ae426082"
)


class _Stub(BaseHTTPRequestHandler):
    calls = 0
    last_body: dict | None = None
    response_code = 200
    response_body = b"{}"
    download_code = 200
    download_body = PNG

    def do_POST(self) -> None:  # noqa: N802
        type(self).calls += 1
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length)
        type(self).last_body = json.loads(raw.decode("utf-8"))
        self.send_response(type(self).response_code)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(type(self).response_body)

    def do_GET(self) -> None:  # noqa: N802
        self.send_response(type(self).download_code)
        self.send_header("Content-Type", "image/png")
        self.end_headers()
        self.wfile.write(type(self).download_body)

    def log_message(self, format: str, *args: object) -> None:
        return


@pytest.fixture
def stub_server():
    _Stub.calls = 0
    _Stub.last_body = None
    _Stub.response_code = 200
    _Stub.response_body = json.dumps(
        {"data": [{"b64_json": base64.b64encode(PNG).decode("ascii")}]}
    ).encode("utf-8")
    _Stub.download_code = 200
    _Stub.download_body = PNG
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Stub)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server
    finally:
        server.shutdown()
        thread.join(timeout=2)


def _settings(stub_server=None, **overrides: str) -> Settings:
    values = {
        "image_provider": "placeholder",
        "image_api_base_url": "https://example.invalid/v1",
        "image_api_key": "replace-with-local-secret",
        "image_model": "replace-with-model-name",
    }
    if stub_server is not None:
        host, port = stub_server.server_address
        values.update(
            {
                "image_provider": "local-stub",
                "image_api_base_url": f"http://{host}:{port}/v1",
                "image_api_key": "stub-secret",
                "image_model": "stub-image-model",
            }
        )
    values.update(overrides)
    return Settings(**values)


def test_placeholder_settings_are_not_configured() -> None:
    status = describe_image(_settings())
    assert status.configured is False
    with pytest.raises(ImageNotConfiguredError):
        generate_image(_settings(), prompt="码头")


def test_generate_sends_verified_seedream_fields(stub_server) -> None:
    result = generate_image(_settings(stub_server), prompt="清晨码头，薄雾")
    assert result.payload == PNG
    assert result.url is None
    assert _Stub.calls == 1
    assert _Stub.last_body == {
        "model": "stub-image-model",
        "prompt": "清晨码头，薄雾",
        "size": "1K",
        "response_format": "b64_json",
        "output_format": "jpeg",
        "watermark": True,
    }
    assert "sequential_image_generation" not in (_Stub.last_body or {})
    assert "stub-secret" not in json.dumps(_Stub.last_body)


def test_provider_http_error_does_not_include_key(stub_server) -> None:
    _Stub.response_code = 500
    _Stub.response_body = b'{"error":"no"}'
    with pytest.raises(ImageProviderError) as caught:
        generate_image(_settings(stub_server), prompt="码头")
    assert "stub-secret" not in str(caught.value)


def test_invalid_json_is_rejected(stub_server) -> None:
    _Stub.response_body = b"not-json"
    with pytest.raises(ImageResponseInvalidError):
        generate_image(_settings(stub_server), prompt="码头")


def test_download_rejects_private_and_credential_urls() -> None:
    with pytest.raises(ImageDownloadError):
        download_image("https://127.0.0.1/secret.png")
    with pytest.raises(ImageDownloadError):
        download_image("http://example.com/a.png")
    with pytest.raises(ImageDownloadError):
        download_image("https://user:pass@cdn.example/a.png")


def test_localhost_download_reads_image(stub_server) -> None:
    host, port = stub_server.server_address
    payload = download_image(f"http://{host}:{port}/still.png")
    assert payload == PNG
