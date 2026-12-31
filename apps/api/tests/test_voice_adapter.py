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
from app.services.asset_files import validate_audio_bytes
from app.services.voice_adapter import (
    VoiceNotConfiguredError,
    VoiceProviderError,
    VoiceResponseInvalidError,
    _macos_say_voices,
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


def _macos_settings(**overrides: str) -> Settings:
    values = {
        "tts_provider": "macos-say",
        "tts_api_base_url": "",
        "tts_api_key": "",
        "tts_model": "say",
        "tts_speaker": "Tingting",
    }
    values.update(overrides)
    return Settings(**values)


def test_macos_say_is_unconfigured_without_say(monkeypatch: pytest.MonkeyPatch) -> None:
    _macos_say_voices.cache_clear()
    monkeypatch.setattr("app.services.voice_adapter.shutil.which", lambda _name: None)
    status = describe_voice(_macos_settings())
    assert status.configured is False
    with pytest.raises(VoiceNotConfiguredError):
        synthesize_speech(_macos_settings(), text="流程清楚。")


def test_macos_say_does_not_need_api_key(monkeypatch: pytest.MonkeyPatch, mp3_bytes: bytes) -> None:
    _macos_say_voices.cache_clear()
    monkeypatch.setattr(
        "app.services.voice_adapter.shutil.which",
        lambda name: f"/usr/bin/{name}" if name in {"say", "ffmpeg"} else None,
    )
    monkeypatch.setattr(
        "app.services.voice_adapter._macos_say_voices",
        lambda: frozenset({"Tingting"}),
    )
    captured: dict[str, object] = {}

    def fake_run(command, **kwargs):  # noqa: ANN001
        captured["command"] = command
        if command[0].endswith("say"):
            Path(command[command.index("-o") + 1]).write_bytes(b"FORM-fake-aiff")
        elif command[0].endswith("ffmpeg"):
            Path(command[-1]).write_bytes(mp3_bytes)
        return subprocess.CompletedProcess(command, 0, b"", b"")

    monkeypatch.setattr("app.services.voice_adapter.subprocess.run", fake_run)
    status = describe_voice(_macos_settings(tts_api_key=""))
    assert status.configured is True
    assert status.provider == "macos-say"
    assert status.speaker == "Tingting"
    payload = synthesize_speech(_macos_settings(tts_api_key="replace-with-local-secret"), text="流程清楚。")
    assert payload == mp3_bytes
    command = captured["command"]
    assert isinstance(command, list)
    assert "流程清楚。" not in json.dumps(status.__dict__)


def test_macos_say_rejects_unknown_speaker(monkeypatch: pytest.MonkeyPatch) -> None:
    _macos_say_voices.cache_clear()
    monkeypatch.setattr(
        "app.services.voice_adapter.shutil.which",
        lambda name: f"/usr/bin/{name}" if name in {"say", "ffmpeg"} else None,
    )
    monkeypatch.setattr(
        "app.services.voice_adapter._macos_say_voices",
        lambda: frozenset({"Tingting"}),
    )
    status = describe_voice(_macos_settings(tts_speaker="NotARealVoice"))
    assert status.configured is False


@pytest.mark.skipif(
    __import__("shutil").which("say") is None or __import__("shutil").which("ffmpeg") is None,
    reason="macOS say and ffmpeg are required for local speech",
)
def test_macos_say_produces_real_speech_mp3(tmp_path: Path) -> None:
    _macos_say_voices.cache_clear()
    payload = synthesize_speech(_macos_settings(), text="个人工作室做内容，流程要清楚。")
    mime, extension, _digest = validate_audio_bytes(payload)
    assert mime == "audio/mpeg"
    assert extension == "mp3"
    assert len(payload) > 1000
    target = tmp_path / "speech.mp3"
    target.write_bytes(payload)
    probe = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=nw=1:nk=1",
            str(target),
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    duration = float(probe.stdout.strip())
    assert duration > 0.8
