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

_VOLCENGINE_MALE = {
    "documentary": ("zh_male_ruyayichen_uranus_bigtts", 0.95, "儒雅逸辰，适合沉稳叙事"),
    "tech": ("zh_male_gaolengchenwen_uranus_bigtts", 1.0, "高冷沉稳，适合清晰理性口播"),
    "knowledge": ("zh_male_yuanboxiaoshu_uranus_bigtts", 1.0, "渊博小叔，适合知识讲解"),
    "story": ("zh_male_cixingjieshuonan_uranus_bigtts", 0.98, "磁性解说男声，适合情绪故事"),
    "entertainment": ("zh_male_huolixiaoge_uranus_bigtts", 1.08, "活力小哥，适合短视频节奏"),
}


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
    speaker, speed, reason = _VOLCENGINE_MALE[content_kind]
    return {
        "aliyun-cosyvoice": VoiceChoice(
            provider="aliyun-cosyvoice",
            model="cosyvoice-v3.5-flash",
            speaker="",
            speed=speed,
            reason="CosyVoice 3.5 Flash 需要本机配置的定制男声音色。" + reason,
        ),
        "volcengine": VoiceChoice(
            provider="volcengine",
            model="seed-tts-2.0",
            speaker=speaker,
            speed=speed,
            reason=reason,
        ),
        "elevenlabs": VoiceChoice(
            provider="elevenlabs",
            model="eleven_v4",
            speaker="",
            speed=speed,
            reason="ElevenLabs 使用本机配置或账号内可用男声。" + reason,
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
