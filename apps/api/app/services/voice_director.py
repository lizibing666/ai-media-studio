"""Rule-based director voice selection. No model API is called."""

from __future__ import annotations

from dataclasses import dataclass

CONTENT_KINDS = ("documentary", "tech", "knowledge", "story", "entertainment")

P01_NARRATION = (
    "个人工作室做内容，最怕的不是没灵感，是流程不清楚。"
    "今天用 45 秒，说清一次真实的脚本生成怎么走。"
    "第一步，从选题生成脚本。选题先定下来，脚本围绕这个选题写，不跑题、不加戏。"
    "第二步，保存为草稿。生成出来的脚本先存成草稿，不直接当成成品，方便后面继续改。"
    "第三步，交给人工审核。草稿交给人来看，由人来判断能不能用、哪里要改。"
    "这三步的顺序是固定的：先有选题，再有脚本，再存草稿，最后人工审核。中间不跳过任何一步。"
    "记住这三个动作：生成脚本、保存草稿、人工审核。"
    "流程清楚，工作室的产出才稳。"
)

# Official IDs from 2026-12-31 Volcengine voice lists. Do not guess.
XIAOTIAN_V2_SPEAKER = "zh_male_taocheng_uranus_bigtts"
XIAOTIAN_V3_SPEAKER = "multi_male_taocheng_v3_uranus_bigtts"

SPEAKER_NAMES = {
    XIAOTIAN_V2_SPEAKER: "小天 2.0",
    XIAOTIAN_V3_SPEAKER: "小天 3.0",
    "zh_male_ruyayichen_uranus_bigtts": "儒雅逸辰 2.0",
    "zh_male_gaolengchenwen_uranus_bigtts": "高冷沉稳 2.0",
    "zh_male_yuanboxiaoshu_uranus_bigtts": "渊博小叔 2.0",
    "zh_male_cixingjieshuonan_uranus_bigtts": "磁性解说男声 2.0",
    "zh_male_huolixiaoge_uranus_bigtts": "活力小哥 2.0",
}

_VOLCENGINE_SPEED = {
    "documentary": 0.95,
    "tech": 1.0,
    "knowledge": 1.0,
    "story": 0.98,
    "entertainment": 1.08,
}


def speaker_name(speaker: str | None) -> str:
    value = (speaker or "").strip()
    if not value:
        return ""
    return SPEAKER_NAMES.get(value, value)


def is_volcengine_tts3_speaker(speaker: str | None) -> bool:
    value = (speaker or "").strip()
    if not value:
        return False
    return value == XIAOTIAN_V3_SPEAKER or "_v3_" in value


VOLCENGINE_TTS3_ON_TTS2_REASON = (
    "小天 3.0 的官方音色 ID 属于豆包语音合成 3.0；"
    "当前试听使用 seed-tts-2.0，2.0 接口只支持 2.0 音色，不能把 3.0 ID 发到 2.0 接口。"
)


@dataclass(frozen=True)
class VoiceChoice:
    provider: str
    model: str
    speaker: str
    speed: float
    reason: str


def normalize_kind(kind: str | None) -> str:
    value = (kind or "knowledge").strip().lower()
    if value not in CONTENT_KINDS:
        return "knowledge"
    return value


def recommend_voices(kind: str | None) -> dict[str, VoiceChoice]:
    content_kind = normalize_kind(kind)
    speed = _VOLCENGINE_SPEED[content_kind]
    return {
        "aliyun-cosyvoice": VoiceChoice(
            provider="aliyun-cosyvoice",
            model="cosyvoice-v3.5-flash",
            speaker="",
            speed=speed,
            reason="CosyVoice 3.5 Flash 需要本机配置的定制男声音色。",
        ),
        "volcengine": VoiceChoice(
            provider="volcengine",
            model="seed-tts-2.0",
            speaker=XIAOTIAN_V3_SPEAKER,
            speed=speed,
            reason=(
                "默认音色为官方文档确认的小天 3.0。"
                + VOLCENGINE_TTS3_ON_TTS2_REASON
            ),
        ),
        "elevenlabs": VoiceChoice(
            provider="elevenlabs",
            model="eleven_v4",
            speaker="",
            speed=speed,
            reason="ElevenLabs 使用本机配置或账号内可用男声。",
        ),
    }


def apply_override(
    choice: VoiceChoice,
    *,
    speaker: str | None = None,
    speed: float | None = None,
    model: str | None = None,
) -> VoiceChoice:
    next_speed = choice.speed if speed is None else float(speed)
    if next_speed < 0.5 or next_speed > 2.0:
        raise ValueError("speed out of range")
    return VoiceChoice(
        provider=choice.provider,
        model=(model or choice.model).strip() or choice.model,
        speaker=(speaker or choice.speaker).strip(),
        speed=next_speed,
        reason=choice.reason,
    )
