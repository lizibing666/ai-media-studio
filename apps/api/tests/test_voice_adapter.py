"""Voice adapter configuration and Doubao TTS parsing. No paid API is called."""

from __future__ import annotations

import base64
import json
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from app.core.config import Settings
from app.services.voice_adapter import (
    VoiceNotConfiguredError,
    VoiceOptions,
    VoiceProviderError,
    VoiceResponseInvalidError,
    describe_voice,
    synthesize_speech,
)


def _mp3_bytes(tmp_path: Path) -> bytes:
    target = tmp_path / "tone.mp3"
    subprocess.check_call(
        [
            "ffmpeg",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:duration=0.2",
            "-ac",
            "1",
            "-ar",
            "24000",
            "-b:a",
            "64k",
            str(target),
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    return target.read_bytes()


class _Stub(BaseHTTPRequestHandler):
    calls = 0
    last_headers: dict[str, str] | None = None
    last_body: dict | None = None
    response_code = 200
    response_body = b"{}"

    def do_POST(self) -> None:  # noqa: N802
        type(self).calls += 1
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length)
        type(self).last_body = json.loads(raw.decode("utf-8"))
        type(self).last_headers = {key: value for key, value in self.headers.items()}
        self.send_response(type(self).response_code)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(type(self).response_body)

    def log_message(self, format: str, *args: object) -> None:
        return


@pytest.fixture
def mp3_bytes(tmp_path: Path) -> bytes:
    return _mp3_bytes(tmp_path)


@pytest.fixture
def stub_server(mp3_bytes: bytes):
    _Stub.calls = 0
    _Stub.last_body = None
    _Stub.last_headers = None
    _Stub.response_code = 200
    encoded = base64.b64encode(mp3_bytes).decode("ascii")
    _Stub.response_body = (
        json.dumps({"code": 0, "message": "OK", "data": encoded})
        + "\n"
        + json.dumps({"code": 20000000, "message": "ok", "data": None})
    ).encode("utf-8")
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
        "tts_provider": "placeholder",
        "tts_api_base_url": "https://example.invalid",
        "tts_api_key": "replace-with-local-secret",
        "tts_model": "replace-with-model-name",
        "tts_speaker": "replace-with-speaker-id",
        "tts_speech_rate": None,
        "tts_emotion": "",
        "tts_emotion_scale": None,
    }
    if stub_server is not None:
        host, port = stub_server.server_address
        values.update(
            {
                "tts_provider": "local-stub",
                "tts_api_base_url": f"http://{host}:{port}",
                "tts_api_key": "stub-voice-secret",
                "tts_model": "stub-voice-model",
                "tts_speaker": "stub-speaker",
            }
        )
    values.update(overrides)
    return Settings(**values)


def test_placeholder_settings_are_not_configured() -> None:
    status = describe_voice(_settings())
    assert status.configured is False
    with pytest.raises(VoiceNotConfiguredError):
        synthesize_speech(_settings(), text="雾还没有散。")


def test_synthesize_sends_verified_tts_fields(stub_server, mp3_bytes: bytes) -> None:
    payload = synthesize_speech(_settings(stub_server), text="雾还没有散。")
    assert payload == mp3_bytes
    assert _Stub.calls == 1
    assert _Stub.last_body == {
        "req_params": {
            "text": "雾还没有散。",
            "speaker": "stub-speaker",
            "audio_params": {"format": "mp3", "sample_rate": 24000},
        }
    }
    headers = _Stub.last_headers or {}
    assert headers.get("X-Api-Key") == "stub-voice-secret"
    assert headers.get("X-Api-Resource-Id") == "stub-voice-model"
    assert headers.get("X-Api-Request-Id")
    assert "stub-voice-secret" not in json.dumps(_Stub.last_body)


def test_provider_http_error_does_not_include_key(stub_server) -> None:
    _Stub.response_code = 500
    _Stub.response_body = b'{"error":"no"}'
    with pytest.raises(VoiceProviderError) as caught:
        synthesize_speech(_settings(stub_server), text="码头")
    assert "stub-voice-secret" not in str(caught.value)


def test_invalid_json_is_rejected(stub_server) -> None:
    _Stub.response_body = b"not-json"
    with pytest.raises(VoiceResponseInvalidError):
        synthesize_speech(_settings(stub_server), text="码头")


def test_empty_audio_is_rejected(stub_server) -> None:
    _Stub.response_body = json.dumps({"code": 0, "message": "OK", "data": None}).encode("utf-8")
    with pytest.raises(VoiceResponseInvalidError):
        synthesize_speech(_settings(stub_server), text="码头")


def test_voice_options_are_sent_inside_audio_params(stub_server, mp3_bytes: bytes) -> None:
    payload = synthesize_speech(
        _settings(stub_server),
        text="语速和情感都要带上。",
        options=VoiceOptions(
            speech_rate=15, loudness_rate=5, emotion="happy", emotion_scale=4
        ),
    )
    assert payload == mp3_bytes
    assert _Stub.last_body["req_params"]["audio_params"] == {
        "format": "mp3",
        "sample_rate": 24000,
        "speech_rate": 15,
        "loudness_rate": 5,
        "emotion": "happy",
        "emotion_scale": 4,
    }


def test_voice_options_from_settings_and_range_validation(stub_server) -> None:
    settings = _settings(
        stub_server, tts_speech_rate="10", tts_emotion="calm"
    )
    synthesize_speech(settings, text="设置里的参数也要生效。")
    audio_params = _Stub.last_body["req_params"]["audio_params"]
    assert audio_params["speech_rate"] == 10
    assert audio_params["emotion"] == "calm"
    assert "loudness_rate" not in audio_params
    with pytest.raises(VoiceResponseInvalidError):
        synthesize_speech(
            _settings(stub_server),
            text="越界参数应被拒绝。",
            options=VoiceOptions(speech_rate=101),
        )
    with pytest.raises(VoiceResponseInvalidError):
        synthesize_speech(
            _settings(stub_server),
            text="情感强度越界。",
            options=VoiceOptions(emotion_scale=6),
        )
