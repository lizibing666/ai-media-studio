"""File-backed multi-vendor audition sessions. No database writes."""

from __future__ import annotations

import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from app.core.config import Settings
from app.services.asset_files import validate_audio_bytes
from app.services.assets import get_storage_root
from app.services.voice_adapter import (
    VoiceNotConfiguredError,
    VoiceProviderError,
    VoiceProviderTimeoutError,
    VoiceResponseInvalidError,
)
from app.services.voice_audition_synth import resolve_elevenlabs_voice, synthesize_audition_clip
from app.services.voice_director import (
    P01_NARRATION,
    VOLCENGINE_TTS3_ON_TTS2_REASON,
    VoiceChoice,
    apply_override,
    is_volcengine_tts3_speaker,
    normalize_kind,
    recommend_voices,
    speaker_name,
)
from app.services.voice_placeholders import configured_value
from app.services.voice_quota import inspect_all

PROVIDERS = ("aliyun-cosyvoice", "volcengine", "elevenlabs")
_SESSION_ID = __import__("re").compile(r"^[0-9a-f-]{36}$")


class AuditionNotFoundError(Exception):
    code = "voice_audition_not_found"


class AuditionClipMissingError(Exception):
    code = "voice_audition_clip_missing"


def audition_root() -> Path:
    return get_storage_root() / "auditions"


def catalog(settings: Settings, *, kind: str | None = None) -> dict:
    content_kind = normalize_kind(kind)
    recommendations = recommend_voices(content_kind)
    aliyun_voice = configured_value(settings.tts_aliyun_voice)
    volcengine_voice = configured_value(settings.tts_volcengine_voice)
    eleven_voice = configured_value(settings.tts_elevenlabs_voice)
    items = []
    for provider, choice in recommendations.items():
        speaker = choice.speaker
        if provider == "aliyun-cosyvoice":
            speaker = aliyun_voice
        elif provider == "volcengine":
            speaker = volcengine_voice or choice.speaker
        elif provider == "elevenlabs":
            speaker = eleven_voice
        items.append(
            {
                "provider": provider,
                "model": choice.model,
                "speaker": speaker,
                "speaker_name": speaker_name(speaker),
                "speed": choice.speed,
                "reason": choice.reason,
            }
        )
    return {
        "content_kind": content_kind,
        "text": P01_NARRATION,
        "character_count": len(P01_NARRATION),
        "recommendations": items,
        "manual_override": True,
    }


def status(settings: Settings) -> dict:
    characters = len(P01_NARRATION)
    decisions = inspect_all(settings, characters=characters)
    return {
        "text": P01_NARRATION,
        "character_count": characters,
        "providers": [
            {
                "provider": item.provider,
                "configured": item.configured,
                "allowed": item.allowed,
                "remaining": item.remaining,
                "unit": item.unit,
                "reason": item.reason,
                "billing_mode": item.billing_mode,
            }
            for item in decisions.values()
        ],
        "paid_calls_allowed": False,
    }


def create_session(
    settings: Settings,
    *,
    content_kind: str | None = None,
    overrides: dict | None = None,
) -> dict:
    kind = normalize_kind(content_kind)
    text = P01_NARRATION
    characters = len(text)
    decisions = inspect_all(settings, characters=characters)
    recommendations = recommend_voices(kind)
    session_id = str(uuid4())
    folder = audition_root() / session_id
    folder.mkdir(parents=True, exist_ok=True)
    clips = []
    for provider in PROVIDERS:
        clips.append(
            _render_clip(
                settings,
                folder,
                provider=provider,
                choice=_choice_for(settings, recommendations[provider], overrides, provider),
                decision=decisions[provider],
                text=text,
            )
        )
    manifest = {
        "id": session_id,
        "created_at": _now(),
        "content_kind": kind,
        "text": text,
        "character_count": characters,
        "source": "p01-voiceover",
        "clips": clips,
        "scores": {},
        "notes": (
            "试听对比不等于成片配音验收。未确认免费额度的供应商已跳过，"
            "没有用测试音频冒充真实供应商结果。"
        ),
    }
    _write_manifest(folder, manifest)
    latest = audition_root() / "latest.json"
    latest.write_text(json.dumps({"id": session_id}, ensure_ascii=False), encoding="utf-8")
    return public_manifest(manifest)


def latest_session() -> dict:
    marker = audition_root() / "latest.json"
    if not marker.is_file():
        raise AuditionNotFoundError
    try:
        session_id = json.loads(marker.read_text(encoding="utf-8")).get("id")
    except (OSError, json.JSONDecodeError, AttributeError):
        raise AuditionNotFoundError from None
    return read_session(str(session_id or ""))


def read_session(session_id: str) -> dict:
    return public_manifest(_load_manifest(session_id))


def clip_path(session_id: str, provider: str) -> Path:
    manifest = _load_manifest(session_id)
    for clip in manifest.get("clips", []):
        if (
            clip.get("provider") == provider
            and clip.get("status") == "generated"
            and clip.get("real_provider_audio") is True
        ):
            path = audition_root() / session_id / f"{provider}.mp3"
            if path.is_file():
                return path
    raise AuditionClipMissingError


def save_scores(session_id: str, scores: dict) -> dict:
    folder = _session_dir(session_id)
    manifest = _load_manifest(session_id)
    cleaned: dict[str, dict] = {}
    for provider, item in scores.items():
        if provider not in PROVIDERS or not isinstance(item, dict):
            continue
        clip = next((row for row in manifest["clips"] if row["provider"] == provider), None)
        if clip is None or clip.get("status") != "generated":
            continue
        cleaned[provider] = {
            "pronunciation": _score(item.get("pronunciation")),
            "naturalness": _score(item.get("naturalness")),
            "rhythm": _score(item.get("rhythm")),
            "emotion": _score(item.get("emotion")),
            "stability": _score(item.get("stability")),
        }
    manifest["scores"] = cleaned
    _write_manifest(folder, manifest)
    return public_manifest(manifest)


def public_manifest(manifest: dict) -> dict:
    clips = []
    for clip in manifest.get("clips", []):
        item = dict(clip)
        item["speaker_name"] = item.get("speaker_name") or speaker_name(item.get("speaker"))
        if item.get("status") == "generated":
            item["audio_path"] = (
                f"/api/v1/voice-auditions/{manifest['id']}/clips/{item['provider']}"
            )
        else:
            item["audio_path"] = None
        clips.append(item)
    return {
        "id": manifest["id"],
        "created_at": manifest["created_at"],
        "content_kind": manifest["content_kind"],
        "text": manifest["text"],
        "character_count": manifest["character_count"],
        "source": manifest["source"],
        "clips": clips,
        "scores": manifest.get("scores") or {},
        "notes": manifest.get("notes") or "",
    }


def _choice_for(
    settings: Settings,
    base: VoiceChoice,
    overrides: dict | None,
    provider: str,
) -> VoiceChoice:
    payload = {}
    if isinstance(overrides, dict) and isinstance(overrides.get(provider), dict):
        payload = overrides[provider]
    speaker = payload.get("speaker")
    if not speaker:
        if provider == "aliyun-cosyvoice":
            speaker = configured_value(settings.tts_aliyun_voice)
        elif provider == "elevenlabs":
            speaker = configured_value(settings.tts_elevenlabs_voice)
        elif provider == "volcengine":
            speaker = configured_value(settings.tts_volcengine_voice) or base.speaker
        else:
            speaker = base.speaker
    model = payload.get("model") or base.model
    if provider == "elevenlabs":
        configured_model = configured_value(settings.tts_elevenlabs_model) or "eleven_v4"
        model = payload.get("model") or configured_model
    speed = payload.get("speed")
    return apply_override(base, speaker=speaker, speed=speed, model=model)


def _render_clip(
    settings: Settings,
    folder: Path,
    *,
    provider: str,
    choice: VoiceChoice,
    decision,
    text: str,
) -> dict:
    started = datetime.now(timezone.utc)
    base = {
        "provider": provider,
        "model": choice.model,
        "speaker": choice.speaker,
        "speaker_name": speaker_name(choice.speaker),
        "speed": choice.speed,
        "generated_at": None,
        "elapsed_ms": None,
        "duration_ms": None,
        "byte_size": None,
        "cost_cny": None,
        "cost_note": "",
        "quota_reason": decision.reason,
        "remaining_quota": decision.remaining,
        "status": "skipped",
        "skip_reason": decision.reason,
        "real_provider_audio": False,
    }
    if provider == "volcengine" and (
        choice.model == "seed-tts-2.0" and is_volcengine_tts3_speaker(choice.speaker)
    ):
        extra = VOLCENGINE_TTS3_ON_TTS2_REASON
        base["skip_reason"] = f"{decision.reason} {extra}".strip()
        return base
    if not decision.allowed:
        return base
    if provider == "elevenlabs" and not choice.speaker:
        resolved = resolve_elevenlabs_voice(settings)
        choice = apply_override(choice, speaker=resolved, speed=choice.speed, model=choice.model)
        base["speaker"] = choice.speaker
        base["speaker_name"] = speaker_name(choice.speaker)
    try:
        audio = synthesize_audition_clip(settings, choice, text=text)
        mime, extension, _digest = validate_audio_bytes(audio)
        if mime != "audio/mpeg" or extension != "mp3":
            raise VoiceResponseInvalidError("provider returned invalid audio")
    except (
        VoiceNotConfiguredError,
        VoiceProviderError,
        VoiceProviderTimeoutError,
        VoiceResponseInvalidError,
        ValueError,
    ) as exc:
        base["status"] = "failed"
        base["skip_reason"] = _public_error(exc)
        return base
    target = folder / f"{provider}.mp3"
    target.write_bytes(audio)
    elapsed_ms = int((datetime.now(timezone.utc) - started).total_seconds() * 1000)
    base.update(
        {
            "status": "generated",
            "skip_reason": "",
            "generated_at": _now(),
            "elapsed_ms": elapsed_ms,
            "duration_ms": _duration_ms(target),
            "byte_size": target.stat().st_size,
            "cost_cny": 0,
            "cost_note": "本次仅消耗已确认的免费额度，实际费用 0。",
            "real_provider_audio": True,
        }
    )
    return base


def _duration_ms(path: Path) -> int | None:
    try:
        probe = subprocess.run(
            [
                "ffprobe",
                "-v",
                "error",
                "-show_entries",
                "format=duration",
                "-of",
                "default=nw=1:nk=1",
                str(path),
            ],
            check=True,
            capture_output=True,
            text=True,
            timeout=15,
        )
        seconds = float(probe.stdout.strip())
    except (OSError, subprocess.SubprocessError, ValueError):
        return None
    return int(round(seconds * 1000))


def _public_error(exc: Exception) -> str:
    if isinstance(exc, VoiceNotConfiguredError):
        return "供应商音色或配置不完整，已跳过合成。"
    if isinstance(exc, VoiceProviderTimeoutError):
        return "供应商超时，结果不明，未保存音频。"
    if isinstance(exc, VoiceProviderError):
        return "供应商返回失败，未保存音频。"
    return "供应商音频无效，未保存音频。"


def _session_dir(session_id: str) -> Path:
    if not _SESSION_ID.fullmatch(session_id or ""):
        raise AuditionNotFoundError
    folder = audition_root() / session_id
    if not folder.is_dir():
        raise AuditionNotFoundError
    return folder


def _load_manifest(session_id: str) -> dict:
    folder = _session_dir(session_id)
    path = folder / "manifest.json"
    if not path.is_file():
        raise AuditionNotFoundError
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        raise AuditionNotFoundError from None
    if not isinstance(payload, dict) or payload.get("id") != session_id:
        raise AuditionNotFoundError
    return payload


def _write_manifest(folder: Path, manifest: dict) -> None:
    path = folder / "manifest.json"
    path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _score(value: object) -> int | None:
    if value in (None, ""):
        return None
    number = int(value)
    if number < 1 or number > 5:
        raise ValueError("score out of range")
    return number
