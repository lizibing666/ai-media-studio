"""Voice provider adapter. Keys stay in process settings, never in errors."""

from __future__ import annotations

import base64
import json
import urllib.error
import urllib.request
from dataclasses import dataclass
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
_ALLOWED_PROVIDERS = frozenset({"volcengine", "local-stub"})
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
class VoiceOptions:
    """Optional delivery controls for seed-tts-2.0.

    Ranges follow the provider protocol: speech_rate and loudness_rate are
    -50..100 (0 is normal), emotion_scale is 1..5 and only applies to
    voices that support the named emotion.  Every field left as None is
    omitted from the request, preserving the legacy payload exactly.
    """

    speech_rate: int | None = None
    loudness_rate: int | None = None
    emotion: str | None = None
    emotion_scale: int | None = None

    def validated(self) -> "VoiceOptions":
        for name, value in (
            ("speech_rate", self.speech_rate),
            ("loudness_rate", self.loudness_rate),
        ):
            if value is not None and not -50 <= value <= 100:
                raise VoiceResponseInvalidError(f"{name} must be between -50 and 100")
        if self.emotion_scale is not None and not 1 <= self.emotion_scale <= 5:
            raise VoiceResponseInvalidError("emotion_scale must be between 1 and 5")
        emotion = self.emotion.strip() if self.emotion else None
        return VoiceOptions(
            speech_rate=self.speech_rate,
            loudness_rate=self.loudness_rate,
            emotion=emotion or None,
            emotion_scale=self.emotion_scale,
        )


def voice_options_from_settings(settings: Settings) -> VoiceOptions:
    return VoiceOptions(
        speech_rate=settings.tts_speech_rate,
        loudness_rate=settings.tts_loudness_rate,
        emotion=settings.tts_emotion or None,
        emotion_scale=settings.tts_emotion_scale,
    ).validated()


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
        _require_config(settings)
    except VoiceNotConfiguredError:
        return VoiceStatus(configured=False, provider=provider, model=model, speaker=speaker)
    return VoiceStatus(configured=True, provider=provider, model=model, speaker=speaker)


def synthesize_speech(
    settings: Settings,
    *,
    text: str,
    options: VoiceOptions | None = None,
) -> bytes:
    config = _require_config(settings)
    narration = text.strip()
    if not narration:
        raise VoiceResponseInvalidError("narration is empty")
    effective = (options or voice_options_from_settings(settings)).validated()
    audio_params: dict[str, object] = {
        "format": "mp3",
        "sample_rate": 24000,
    }
    if effective.speech_rate is not None:
        audio_params["speech_rate"] = effective.speech_rate
    if effective.loudness_rate is not None:
        audio_params["loudness_rate"] = effective.loudness_rate
    if effective.emotion is not None:
        audio_params["emotion"] = effective.emotion
    if effective.emotion_scale is not None:
        audio_params["emotion_scale"] = effective.emotion_scale
    body = {
        "req_params": {
            "text": narration,
            "speaker": config.speaker,
            "audio_params": audio_params,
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
