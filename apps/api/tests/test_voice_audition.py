"""Multi-vendor audition gates. Tests never call paid APIs."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import app
from app.services.voice_adapter import VoiceResponseInvalidError
from app.services.voice_audition_synth import synthesize_audition_clip
from app.services.voice_director import (
    P01_NARRATION,
    XIAOTIAN_V2_SPEAKER,
    XIAOTIAN_V3_SPEAKER,
    VoiceChoice,
    recommend_voices,
)
from app.services.voice_quota import inspect_aliyun, inspect_elevenlabs, inspect_volcengine


def _settings(**overrides: str) -> Settings:
    values = {
        "tts_provider": "placeholder",
        "tts_api_key": "replace-with-local-secret",
        "tts_aliyun_api_key": "replace-with-local-secret",
        "tts_aliyun_workspace_id": "replace-with-workspace-id",
        "tts_aliyun_voice": "replace-with-speaker-id",
        "tts_volcengine_api_key": "replace-with-local-secret",
        "tts_volcengine_access_key": "replace-with-local-secret",
        "tts_volcengine_secret_key": "replace-with-local-secret",
        "tts_elevenlabs_api_key": "replace-with-local-secret",
        "tts_elevenlabs_voice": "replace-with-speaker-id",
        "tts_elevenlabs_model": "eleven_v4",
        "tts_volcengine_voice": "replace-with-speaker-id",
    }
    values.update(overrides)
    return Settings(**values)


def _mp3_bytes(tmp_path: Path) -> bytes:
    target = tmp_path / "tone.mp3"
    subprocess.check_call(
        [
            "ffmpeg",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:duration=0.3",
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


def test_p01_narration_is_shared_chinese_copy() -> None:
    assert "个人工作室做内容" in P01_NARRATION
    assert "流程清楚，工作室的产出才稳。" in P01_NARRATION
    assert len(P01_NARRATION) == 239


def test_director_defaults_volcengine_to_official_xiaotian_v3() -> None:
    knowledge = recommend_voices("knowledge")
    entertainment = recommend_voices("entertainment")
    assert XIAOTIAN_V3_SPEAKER == "multi_male_taocheng_v3_uranus_bigtts"
    assert XIAOTIAN_V2_SPEAKER == "zh_male_taocheng_uranus_bigtts"
    assert knowledge["volcengine"].speaker == XIAOTIAN_V3_SPEAKER
    assert entertainment["volcengine"].speaker == XIAOTIAN_V3_SPEAKER
    assert knowledge["volcengine"].model == "seed-tts-2.0"
    assert "小天 3.0" in knowledge["volcengine"].reason
    assert knowledge["aliyun-cosyvoice"].model == "cosyvoice-v3.5-flash"
    assert knowledge["elevenlabs"].model == "eleven_v4"


def test_unconfigured_providers_are_skipped() -> None:
    settings = _settings()
    chars = len(P01_NARRATION)
    assert inspect_aliyun(settings, characters=chars).allowed is False
    assert inspect_volcengine(settings, characters=chars).allowed is False
    assert inspect_elevenlabs(settings, characters=chars).allowed is False


def test_aliyun_key_still_cannot_confirm_quota() -> None:
    settings = _settings(
        tts_aliyun_api_key="stub-aliyun-secret",
        tts_aliyun_workspace_id="ws-demo",
        tts_aliyun_voice="custom-male",
    )
    decision = inspect_aliyun(settings, characters=len(P01_NARRATION))
    assert decision.configured is True
    assert decision.allowed is False
    assert "不能查询剩余免费额度" in decision.reason
    assert "stub-aliyun-secret" not in decision.reason


def test_volcengine_without_openapi_keys_is_skipped() -> None:
    settings = _settings(tts_volcengine_api_key="stub-volc-secret")
    decision = inspect_volcengine(settings, characters=len(P01_NARRATION))
    assert decision.configured is True
    assert decision.allowed is False
    assert "自动按后付费计费" in decision.reason
    assert "stub-volc-secret" not in decision.reason


def test_volcengine_remaining_quota_still_cannot_allow_postpaid(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = _settings(
        tts_volcengine_api_key="stub-volc-secret",
        tts_volcengine_access_key="stub-access",
        tts_volcengine_secret_key="stub-secret",
    )

    def fake_remaining(_access: str, _secret: str) -> tuple[int, bool]:
        return 20000, True

    monkeypatch.setattr("app.services.voice_quota._volcengine_free_remaining", fake_remaining)
    decision = inspect_volcengine(settings, characters=len(P01_NARRATION))
    assert decision.configured is True
    assert decision.allowed is False
    assert decision.remaining == 20000
    assert decision.billing_mode == "overage_possible"
    assert "20000" in decision.reason
    assert "stub-volc-secret" not in decision.reason
    assert "stub-secret" not in json.dumps(decision.__dict__)


def test_volcengine_tts3_speaker_is_not_sent_to_tts2() -> None:
    settings = _settings(tts_volcengine_api_key="stub-volc-secret")
    choice = VoiceChoice(
        provider="volcengine",
        model="seed-tts-2.0",
        speaker=XIAOTIAN_V3_SPEAKER,
        speed=1.0,
        reason="小天 3.0",
    )
    with pytest.raises(VoiceResponseInvalidError):
        synthesize_audition_clip(settings, choice, text=P01_NARRATION)


def test_elevenlabs_paid_or_overage_is_blocked(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = _settings(tts_elevenlabs_api_key="stub-eleven-secret")

    def fake_subscription(_key: str) -> dict:
        return {
            "tier": "starter",
            "character_count": 10,
            "character_limit": 30000,
            "max_credit_limit_extension": 0,
        }

    monkeypatch.setattr("app.services.voice_quota._elevenlabs_subscription", fake_subscription)
    decision = inspect_elevenlabs(settings, characters=20)
    assert decision.allowed is False
    assert "不是 Free" in decision.reason

    def fake_free_overage(_key: str) -> dict:
        return {
            "tier": "free",
            "character_count": 10,
            "character_limit": 10000,
            "max_credit_limit_extension": 1000,
        }

    monkeypatch.setattr("app.services.voice_quota._elevenlabs_subscription", fake_free_overage)
    overage = inspect_elevenlabs(settings, characters=20)
    assert overage.allowed is False
    assert "超额" in overage.reason


def test_elevenlabs_free_quota_can_allow(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = _settings(tts_elevenlabs_api_key="stub-eleven-secret")

    def fake_free(_key: str) -> dict:
        return {
            "tier": "free",
            "character_count": 10,
            "character_limit": 10000,
            "max_credit_limit_extension": 0,
        }

    monkeypatch.setattr("app.services.voice_quota._elevenlabs_subscription", fake_free)
    decision = inspect_elevenlabs(settings, characters=20)
    assert decision.allowed is True
    assert decision.remaining == 9990
    assert "stub-eleven-secret" not in json.dumps(decision.__dict__)


@pytest.fixture
def storage_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path / "storage"
    (root / "auditions").mkdir(parents=True)
    monkeypatch.setattr("app.services.voice_audition.get_storage_root", lambda: root)
    return root


def test_create_session_skips_without_mock_audio(
    storage_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("app.api.v1.voice_auditions.get_settings", lambda: _settings())
    client = TestClient(app)
    response = client.post("/api/v1/voice-auditions", json={"content_kind": "knowledge"})
    assert response.status_code == 200
    payload = response.json()
    assert payload["text"] == P01_NARRATION
    assert len(payload["clips"]) == 3
    clips = {item["provider"]: item for item in payload["clips"]}
    assert clips["volcengine"]["speaker"] == XIAOTIAN_V3_SPEAKER
    assert clips["volcengine"]["speaker_name"] == "小天 3.0"
    assert clips["volcengine"]["model"] == "seed-tts-2.0"
    assert "3.0" in clips["volcengine"]["skip_reason"]
    for clip in payload["clips"]:
        assert clip["status"] == "skipped"
        assert clip["real_provider_audio"] is False
        assert clip["audio_path"] is None
        assert clip["skip_reason"]
    leftovers = list((storage_root / "auditions").rglob("*.mp3"))
    assert leftovers == []
    latest = client.get("/api/v1/voice-auditions/latest")
    assert latest.status_code == 200
    missing = client.get(f"/api/v1/voice-auditions/{payload['id']}/clips/volcengine")
    assert missing.status_code == 404


def test_allowed_quota_still_blocks_xiaotian_v3_on_tts2(
    storage_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    called = {"synth": False}

    def fake_inspect(_settings: Settings, *, characters: int):
        from app.services.voice_quota import QuotaDecision

        del characters
        return {
            "aliyun-cosyvoice": QuotaDecision(
                "aliyun-cosyvoice", False, False, None, "characters", "skip aliyun", "unknown"
            ),
            "volcengine": QuotaDecision(
                "volcengine", True, True, 20000, "characters", "free remaining", "free_quota"
            ),
            "elevenlabs": QuotaDecision(
                "elevenlabs", False, False, None, "characters", "skip eleven", "unknown"
            ),
        }

    def fail_synth(*_args, **_kwargs):
        called["synth"] = True
        raise AssertionError("tts 3.0 speaker must not be synthesized on seed-tts-2.0")

    monkeypatch.setattr("app.services.voice_audition.inspect_all", fake_inspect)
    monkeypatch.setattr("app.services.voice_audition.synthesize_audition_clip", fail_synth)
    monkeypatch.setattr("app.api.v1.voice_auditions.get_settings", lambda: _settings())
    client = TestClient(app)
    created = client.post("/api/v1/voice-auditions", json={"content_kind": "knowledge"})
    assert created.status_code == 200
    clip = next(item for item in created.json()["clips"] if item["provider"] == "volcengine")
    assert clip["status"] == "skipped"
    assert clip["real_provider_audio"] is False
    assert "3.0" in clip["skip_reason"]
    assert called["synth"] is False
    assert list((storage_root / "auditions").rglob("*.mp3")) == []


def test_generated_flag_without_real_audio_is_not_served(
    storage_root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    audio = _mp3_bytes(tmp_path)
    session_id = "22222222-2222-2222-2222-222222222222"
    folder = storage_root / "auditions" / session_id
    folder.mkdir(parents=True)
    (folder / "volcengine.mp3").write_bytes(audio)
    (folder / "manifest.json").write_text(
        json.dumps(
            {
                "id": session_id,
                "created_at": "2026-12-31T00:00:00+00:00",
                "content_kind": "knowledge",
                "text": P01_NARRATION,
                "character_count": len(P01_NARRATION),
                "source": "p01-voiceover",
                "clips": [
                    {
                        "provider": "volcengine",
                        "status": "generated",
                        "real_provider_audio": False,
                    }
                ],
                "scores": {},
                "notes": "",
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr("app.api.v1.voice_auditions.get_settings", lambda: _settings())
    client = TestClient(app)
    missing = client.get(f"/api/v1/voice-auditions/{session_id}/clips/volcengine")
    assert missing.status_code == 404


def test_generated_clip_is_served_only_after_real_synth(
    storage_root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    audio = _mp3_bytes(tmp_path)

    def fake_inspect(_settings: Settings, *, characters: int):
        from app.services.voice_quota import QuotaDecision

        del characters
        return {
            "aliyun-cosyvoice": QuotaDecision(
                "aliyun-cosyvoice", False, False, None, "characters", "skip aliyun", "unknown"
            ),
            "volcengine": QuotaDecision(
                "volcengine", True, True, 1000, "characters", "free", "free_quota"
            ),
            "elevenlabs": QuotaDecision(
                "elevenlabs", False, False, None, "characters", "skip eleven", "unknown"
            ),
        }

    monkeypatch.setattr("app.services.voice_audition.inspect_all", fake_inspect)
    monkeypatch.setattr(
        "app.services.voice_audition.synthesize_audition_clip",
        lambda *_args, **_kwargs: audio,
    )
    monkeypatch.setattr("app.api.v1.voice_auditions.get_settings", lambda: _settings())
    client = TestClient(app)
    created = client.post(
        "/api/v1/voice-auditions",
        json={
            "content_kind": "documentary",
            "overrides": {"volcengine": {"speaker": XIAOTIAN_V2_SPEAKER}},
        },
    )
    assert created.status_code == 200
    payload = created.json()
    clips = {item["provider"]: item for item in payload["clips"]}
    assert clips["volcengine"]["status"] == "generated"
    assert clips["volcengine"]["real_provider_audio"] is True
    assert clips["volcengine"]["speaker"] == XIAOTIAN_V2_SPEAKER
    assert clips["volcengine"]["speaker_name"] == "小天 2.0"
    assert clips["aliyun-cosyvoice"]["status"] == "skipped"
    assert clips["elevenlabs"]["status"] == "skipped"
    file_response = client.get(clips["volcengine"]["audio_path"])
    assert file_response.status_code == 200
    assert file_response.content == audio
    scored = client.post(
        f"/api/v1/voice-auditions/{payload['id']}/scores",
        json={"scores": {"volcengine": {"pronunciation": 4, "naturalness": 5}}},
    )
    assert scored.status_code == 200
    assert scored.json()["scores"]["volcengine"]["pronunciation"] == 4
    status = client.get("/api/v1/voice-auditions/status")
    assert status.status_code == 200
    assert status.json()["paid_calls_allowed"] is False
    catalog = client.get("/api/v1/voice-auditions/catalog?content_kind=tech")
    assert catalog.status_code == 200
    assert catalog.json()["content_kind"] == "tech"
    volcengine = next(
        item for item in catalog.json()["recommendations"] if item["provider"] == "volcengine"
    )
    assert volcengine["speaker"] == XIAOTIAN_V3_SPEAKER
    assert volcengine["speaker_name"] == "小天 3.0"
    assert volcengine["model"] == "seed-tts-2.0"
