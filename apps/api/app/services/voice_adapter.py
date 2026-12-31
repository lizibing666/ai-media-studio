"""Voice provider adapter. Keys stay in process settings, never in errors."""

from __future__ import annotations

import base64
import json
import shutil
import subprocess
import tempfile
import urllib.error
import urllib.request
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlparse
from uuid import uuid4

from app.core.config import Settings
from app.services.asset_files import max_upload_bytes

_PLACEHOLDERS = frozenset(
    {
        "",
        "placeholder",
        "replace-with-local-secret",
        "replace-with-model-name",
        "replace-with-speaker-id",
        "change-me",
        "https://example.invalid",
        "https://example.invalid/v1",
    }
)
_GENERATE_TIMEOUT_SECONDS = 60
_MACOS_SAY_PROVIDER = "macos-say"
_MACOS_SAY_MODEL = "say"
_MACOS_SAY_DEFAULT_SPEAKER = "Tingting"
_ALLOWED_PROVIDERS = frozenset({"volcengine", "local-stub", _MACOS_SAY_PROVIDER})
_SUCCESS_CODES = frozenset({0, 20000000})


class VoiceNotConfiguredError(Exception):
    code = "voice_not_configured"


class VoiceProviderError(Exception):
    code = "voice_provider_error"


class VoiceProviderTimeoutError(Exception):
    code = "voice_provider_result_unknown"


class VoiceResponseInvalidError(Exception):
    code = "voice_response_invalid"


@dataclass(frozen=True)
class VoiceStatus:
    configured: bool
    provider: str
    model: str
    speaker: str


def describe_voice(settings: Settings) -> VoiceStatus:
    provider = (settings.tts_provider or "").strip()
    model = (settings.tts_model or "").strip()
    speaker = (settings.tts_speaker or "").strip()
    try:
        config = _require_config(settings)
    except VoiceNotConfiguredError:
        return VoiceStatus(configured=False, provider=provider, model=model, speaker=speaker)
    return VoiceStatus(
        configured=True,
        provider=config.provider,
        model=config.model,
        speaker=config.speaker,
    )


def synthesize_speech(settings: Settings, *, text: str) -> bytes:
    config = _require_config(settings)
    narration = text.strip()
    if not narration:
        raise VoiceResponseInvalidError("narration is empty")
    if config.provider == _MACOS_SAY_PROVIDER:
        return _synthesize_macos_say(config.speaker, narration)
    body = {
        "req_params": {
            "text": narration,
            "speaker": config.speaker,
            "audio_params": {
                "format": "mp3",
                "sample_rate": 24000,
            },
        }
    }
    payload = json.dumps(body, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(
        config.generate_url,
        data=payload,
        method="POST",
        headers={
            "X-Api-Key": config.api_key,
            "X-Api-Resource-Id": config.model,
            "X-Api-Request-Id": str(uuid4()),
            "Content-Type": "application/json",
            "Accept": "application/json",
            "Connection": "keep-alive",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=_GENERATE_TIMEOUT_SECONDS) as response:
            raw = response.read()
    except TimeoutError:
        raise VoiceProviderTimeoutError("provider request timed out") from None
    except urllib.error.HTTPError as exc:
        raise VoiceProviderError(f"provider returned HTTP {exc.code}") from None
    except urllib.error.URLError as exc:
        if isinstance(exc.reason, TimeoutError) or "timed out" in str(exc.reason).lower():
            raise VoiceProviderTimeoutError("provider request timed out") from None
        raise VoiceProviderError("provider request failed") from None
    return _parse_stream(raw)


@dataclass(frozen=True)
class _VoiceConfig:
    provider: str
    model: str
    speaker: str
    api_key: str
    generate_url: str


def _require_config(settings: Settings) -> _VoiceConfig:
    provider = (settings.tts_provider or "").strip()
    if provider.lower() == _MACOS_SAY_PROVIDER:
        return _require_macos_say_config(settings)
    base = (settings.tts_api_base_url or "").strip()
    key = (settings.tts_api_key or "").strip()
    model = (settings.tts_model or "").strip()
    speaker = (settings.tts_speaker or "").strip()
    if (
        provider.lower() in _PLACEHOLDERS
        or key.lower() in _PLACEHOLDERS
        or model.lower() in _PLACEHOLDERS
        or speaker.lower() in _PLACEHOLDERS
        or not base
        or "example.invalid" in base.lower()
        or provider.lower() not in _ALLOWED_PROVIDERS
    ):
        raise VoiceNotConfiguredError
    parsed = urlparse(base)
    host = (parsed.hostname or "").lower()
    local_http = parsed.scheme == "http" and host in {"127.0.0.1", "localhost"}
    if parsed.scheme == "https" or local_http:
        if parsed.username or parsed.password or parsed.query or parsed.fragment:
            raise VoiceNotConfiguredError
        generate_url = base.rstrip("/") + "/api/v3/tts/unidirectional"
        return _VoiceConfig(
            provider=provider,
            model=model,
            speaker=speaker,
            api_key=key,
            generate_url=generate_url,
        )
    raise VoiceNotConfiguredError


def _require_macos_say_config(settings: Settings) -> _VoiceConfig:
    if shutil.which("say") is None or shutil.which("ffmpeg") is None:
        raise VoiceNotConfiguredError
    raw_speaker = (settings.tts_speaker or "").strip()
    speaker = (
        _MACOS_SAY_DEFAULT_SPEAKER
        if raw_speaker.lower() in _PLACEHOLDERS
        else raw_speaker
    )
    if speaker not in _macos_say_voices():
        raise VoiceNotConfiguredError
    raw_model = (settings.tts_model or "").strip()
    model = _MACOS_SAY_MODEL if raw_model.lower() in _PLACEHOLDERS else raw_model
    return _VoiceConfig(
        provider=_MACOS_SAY_PROVIDER,
        model=model,
        speaker=speaker,
        api_key="",
        generate_url="",
    )


@lru_cache(maxsize=1)
def _macos_say_voices() -> frozenset[str]:
    say_bin = shutil.which("say")
    if say_bin is None:
        return frozenset()
    try:
        completed = subprocess.run(
            [say_bin, "-v", "?"],
            check=False,
            capture_output=True,
            text=True,
            timeout=10,
        )
    except (OSError, subprocess.TimeoutExpired):
        return frozenset()
    voices: set[str] = set()
    for line in (completed.stdout or "").splitlines():
        name = line.split(None, 1)[0].strip() if line.strip() else ""
        if name:
            voices.add(name)
    return frozenset(voices)


def _synthesize_macos_say(speaker: str, text: str) -> bytes:
    say_bin = shutil.which("say")
    ffmpeg_bin = shutil.which("ffmpeg")
    if say_bin is None or ffmpeg_bin is None:
        raise VoiceNotConfiguredError
    with tempfile.TemporaryDirectory(prefix="macos-say-") as tmp:
        aiff_path = Path(tmp) / "speech.aiff"
        mp3_path = Path(tmp) / "speech.mp3"
        try:
            subprocess.run(
                [say_bin, "-v", speaker, "-o", str(aiff_path), text],
                check=True,
                capture_output=True,
                timeout=_GENERATE_TIMEOUT_SECONDS,
            )
        except subprocess.TimeoutExpired:
            raise VoiceProviderTimeoutError("provider request timed out") from None
        except (OSError, subprocess.CalledProcessError):
            raise VoiceProviderError("provider request failed") from None
        if not aiff_path.is_file() or aiff_path.stat().st_size == 0:
            raise VoiceResponseInvalidError("provider returned no audio")
        try:
            subprocess.run(
                [
                    ffmpeg_bin,
                    "-y",
                    "-i",
                    str(aiff_path),
                    "-codec:a",
                    "libmp3lame",
                    "-q:a",
                    "4",
                    str(mp3_path),
                ],
                check=True,
                capture_output=True,
                timeout=_GENERATE_TIMEOUT_SECONDS,
            )
        except subprocess.TimeoutExpired:
            raise VoiceProviderTimeoutError("provider request timed out") from None
        except (OSError, subprocess.CalledProcessError):
            raise VoiceProviderError("provider request failed") from None
        if not mp3_path.is_file():
            raise VoiceResponseInvalidError("provider returned no audio")
        payload = mp3_path.read_bytes()
    if not payload:
        raise VoiceResponseInvalidError("provider returned no audio")
    if len(payload) > max_upload_bytes():
        raise VoiceResponseInvalidError("provider returned oversized audio")
    return payload


def _parse_stream(raw: bytes) -> bytes:
    if not raw:
        raise VoiceResponseInvalidError("provider response is empty")
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        raise VoiceResponseInvalidError("provider response is not JSON") from None
    chunks: list[bytes] = []
    decoder = json.JSONDecoder()
    index = 0
    length = len(text)
    saw_object = False
    while index < length:
        while index < length and text[index].isspace():
            index += 1
        if index >= length:
            break
        try:
            document, end = decoder.raw_decode(text, index)
        except json.JSONDecodeError:
            raise VoiceResponseInvalidError("provider response is not JSON") from None
        saw_object = True
        index = end
        if not isinstance(document, dict):
            raise VoiceResponseInvalidError("provider response is invalid")
        code = document.get("code")
        if code not in _SUCCESS_CODES:
            raise VoiceProviderError("provider returned a synthesis error")
        encoded = document.get("data")
        if encoded in (None, ""):
            continue
        if not isinstance(encoded, str):
            raise VoiceResponseInvalidError("provider returned invalid audio data")
        try:
            piece = base64.b64decode(encoded, validate=True)
        except (ValueError, TypeError):
            raise VoiceResponseInvalidError("provider returned invalid audio data") from None
        if piece:
            chunks.append(piece)
            if sum(len(item) for item in chunks) > max_upload_bytes():
                raise VoiceResponseInvalidError("provider returned oversized audio")
    if not saw_object:
        raise VoiceResponseInvalidError("provider response is not JSON")
    payload = b"".join(chunks)
    if not payload:
        raise VoiceResponseInvalidError("provider returned no audio")
    return payload
