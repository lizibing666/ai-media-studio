"""Audition synthesizers. Keys stay in settings and never appear in errors."""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from urllib.parse import urlencode
from uuid import uuid4

from app.core.config import Settings
from app.services.asset_files import max_upload_bytes
from app.services.voice_adapter import (
    VoiceNotConfiguredError,
    VoiceProviderError,
    VoiceProviderTimeoutError,
    VoiceResponseInvalidError,
    _parse_stream,
)
from app.services.voice_director import VoiceChoice, is_volcengine_tts3_speaker
from app.services.voice_placeholders import configured_value
from app.services.voice_quota import _volcengine_api_key, safe_https_url

_TIMEOUT_SECONDS = 60


def synthesize_audition_clip(settings: Settings, choice: VoiceChoice, *, text: str) -> bytes:
    narration = text.strip()
    if not narration:
        raise VoiceResponseInvalidError("narration is empty")
    if choice.provider == "volcengine":
        return _synthesize_volcengine(settings, choice, narration)
    if choice.provider == "aliyun-cosyvoice":
        return _synthesize_aliyun(settings, choice, narration)
    if choice.provider == "elevenlabs":
        return _synthesize_elevenlabs(settings, choice, narration)
    raise VoiceNotConfiguredError


def resolve_elevenlabs_voice(settings: Settings) -> str:
    configured = configured_value(settings.tts_elevenlabs_voice)
    if configured:
        return configured
    key = configured_value(settings.tts_elevenlabs_api_key)
    if not key:
        return ""
    request = urllib.request.Request(
        "https://api.elevenlabs.io/v2/voices?category=premade&page_size=30",
        method="GET",
        headers={"xi-api-key": key, "Accept": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=_TIMEOUT_SECONDS) as response:
            raw = response.read()
    except Exception:
        return ""
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return ""
    voices = payload.get("voices") if isinstance(payload, dict) else None
    if not isinstance(voices, list):
        return ""
    male_id = ""
    first_id = ""
    for item in voices:
        if not isinstance(item, dict):
            continue
        voice_id = str(item.get("voice_id") or "").strip()
        if not voice_id:
            continue
        if not first_id:
            first_id = voice_id
        labels = item.get("labels") if isinstance(item.get("labels"), dict) else {}
        gender = str(labels.get("gender") or item.get("gender") or "").lower()
        if gender in {"male", "masculine"}:
            male_id = voice_id
            break
    return male_id or first_id


def _synthesize_volcengine(settings: Settings, choice: VoiceChoice, text: str) -> bytes:
    api_key = _volcengine_api_key(settings)
    speaker = (
        choice.speaker
        or configured_value(settings.tts_volcengine_voice)
        or configured_value(settings.tts_speaker)
    )
    if not api_key or not speaker:
        raise VoiceNotConfiguredError
    if is_volcengine_tts3_speaker(speaker):
        raise VoiceResponseInvalidError("tts 3.0 speaker cannot use seed-tts-2.0")
    speech_rate = max(-50, min(100, int(round((choice.speed - 1.0) * 100))))
    body = {
        "req_params": {
            "text": text,
            "speaker": speaker,
            "audio_params": {
                "format": "mp3",
                "sample_rate": 24000,
                "speech_rate": speech_rate,
            },
        }
    }
    raw = _post_json(
        "https://openspeech.bytedance.com/api/v3/tts/unidirectional",
        body,
        {
            "X-Api-Key": api_key,
            "X-Api-Resource-Id": "seed-tts-2.0",
            "X-Api-Request-Id": str(uuid4()),
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
    )
    return _parse_stream(raw)


def _synthesize_aliyun(settings: Settings, choice: VoiceChoice, text: str) -> bytes:
    api_key = configured_value(settings.tts_aliyun_api_key)
    workspace = configured_value(settings.tts_aliyun_workspace_id)
    voice = choice.speaker or configured_value(settings.tts_aliyun_voice)
    if not api_key or not workspace or not voice:
        raise VoiceNotConfiguredError
    url = (
        f"https://{workspace}.cn-beijing.maas.aliyuncs.com"
        "/api/v1/services/audio/tts/SpeechSynthesizer"
    )
    body = {
        "model": "cosyvoice-v3.5-flash",
        "input": {
            "text": text,
            "voice": voice,
            "format": "mp3",
            "sample_rate": 24000,
            "rate": choice.speed,
        },
    }
    raw = _post_json(
        url,
        body,
        {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
    )
    try:
        document = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise VoiceResponseInvalidError("provider response is not JSON") from None
    output = document.get("output") if isinstance(document, dict) else None
    audio = output.get("audio") if isinstance(output, dict) else None
    audio_url = audio.get("url") if isinstance(audio, dict) else None
    if not isinstance(audio_url, str) or not audio_url:
        raise VoiceResponseInvalidError("provider returned no audio")
    return _download_https(audio_url)


def _synthesize_elevenlabs(settings: Settings, choice: VoiceChoice, text: str) -> bytes:
    api_key = configured_value(settings.tts_elevenlabs_api_key)
    voice = choice.speaker or resolve_elevenlabs_voice(settings)
    model = choice.model if choice.model in {"eleven_v4", "eleven_v3"} else "eleven_v4"
    if not api_key or not voice:
        raise VoiceNotConfiguredError
    query = urlencode({"output_format": "mp3_44100_128"})
    url = f"https://api.elevenlabs.io/v1/text-to-speech/{voice}?{query}"
    body = {"text": text, "model_id": model, "language_code": "zh"}
    payload = json.dumps(body, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(
        url,
        data=payload,
        method="POST",
        headers={
            "xi-api-key": api_key,
            "Content-Type": "application/json",
            "Accept": "audio/mpeg",
        },
    )
    audio = _read_request(request)
    if not audio:
        raise VoiceResponseInvalidError("provider returned no audio")
    if len(audio) > max_upload_bytes():
        raise VoiceResponseInvalidError("provider returned oversized audio")
    return audio


def _post_json(url: str, body: dict, headers: dict[str, str]) -> bytes:
    payload = json.dumps(body, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(url, data=payload, method="POST", headers=headers)
    return _read_request(request)


def _download_https(url: str) -> bytes:
    safe_https_url(url)
    request = urllib.request.Request(url, method="GET")
    audio = _read_request(request)
    if not audio:
        raise VoiceResponseInvalidError("provider returned no audio")
    if len(audio) > max_upload_bytes():
        raise VoiceResponseInvalidError("provider returned oversized audio")
    return audio


def _read_request(request: urllib.request.Request) -> bytes:
    try:
        with urllib.request.urlopen(request, timeout=_TIMEOUT_SECONDS) as response:
            return response.read()
    except TimeoutError:
        raise VoiceProviderTimeoutError("provider request timed out") from None
    except urllib.error.HTTPError as exc:
        raise VoiceProviderError(f"provider returned HTTP {exc.code}") from None
    except urllib.error.URLError as exc:
        if isinstance(exc.reason, TimeoutError) or "timed out" in str(exc.reason).lower():
            raise VoiceProviderTimeoutError("provider request timed out") from None
        raise VoiceProviderError("provider request failed") from None
