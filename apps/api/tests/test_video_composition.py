"""FFmpeg composition rendering with generated media. No paid API is called."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from app.services.video_composition import (
    CompositionInputError,
    CompositionShot,
    build_ass_subtitles,
    compose_video,
    split_subtitle_cues,
)


def _image(path: Path, color: str) -> Path:
    subprocess.check_call(
        [
            "ffmpeg", "-y", "-v", "error", "-f", "lavfi",
            "-i", f"color=c={color}:s=720x1280", "-frames:v", "1", str(path),
        ]
    )
    return path


def _tone(path: Path, frequency: int, duration: float) -> Path:
    subprocess.check_call(
        [
            "ffmpeg", "-y", "-v", "error", "-f", "lavfi",
            "-i", f"sine=frequency={frequency}:duration={duration}",
            "-ac", "1", "-ar", "24000", "-b:a", "64k", str(path),
        ]
    )
    return path


def _probe(path: Path) -> dict:
    raw = subprocess.check_output(
        [
            "ffprobe", "-v", "error", "-show_streams", "-show_format",
            "-of", "json", str(path),
        ],
        text=True,
    )
    return json.loads(raw)


def test_split_subtitle_cues_on_sentences_and_long_clauses() -> None:
    cues = split_subtitle_cues(
        "第一句讲清楚问题。第二句给出方法，包含很多很多细节需要拆开显示才不会太长！"
    )
    assert cues[0] == "第一句讲清楚问题。"
    assert len(cues) >= 3
    assert all(len(cue) <= 25 for cue in cues)


def test_build_ass_subtitles_uses_cjk_font_and_timing() -> None:
    document = build_ass_subtitles([(0.0, 4.0, "你好世界。这是第二句。")])
    assert "Noto Sans CJK SC" in document
    assert "Dialogue: 0,0:00:00.00," in document
    assert "你好世界。" in document


def test_compose_video_renders_vertical_mp4_with_audio(tmp_path: Path) -> None:
    shots = [
        CompositionShot(
            image_path=_image(tmp_path / "a.png", "0x224488"),
            narration="第一个镜头，这是字幕测试。画面缓慢推近。",
            audio_path=_tone(tmp_path / "a.mp3", 330, 2.0),
        ),
        CompositionShot(
            image_path=_image(tmp_path / "b.png", "0x884422"),
            narration="第二个镜头，配音拼接和响度标准化都在这里完成。",
            audio_path=_tone(tmp_path / "b.mp3", 440, 2.0),
        ),
    ]
    output = tmp_path / "composed.mp4"
    result = compose_video(shots, output, width=540, height=960)
    assert output.is_file() and output.stat().st_size > 10_000
    assert result.shot_count == 2
    assert 4.0 <= result.duration_seconds <= 4.8
    probe = _probe(output)
    video = next(s for s in probe["streams"] if s["codec_type"] == "video")
    audio = next(s for s in probe["streams"] if s["codec_type"] == "audio")
    assert (video["width"], video["height"]) == (540, 960)
    assert video["codec_name"] == "h264"
    assert audio["codec_name"] == "aac"


def test_compose_video_with_bgm_ducking(tmp_path: Path) -> None:
    shot = CompositionShot(
        image_path=_image(tmp_path / "a.png", "0x225544"),
        narration="背景音乐会自动避让旁白。",
        audio_path=_tone(tmp_path / "voice.mp3", 392, 2.0),
    )
    bgm = _tone(tmp_path / "bgm.mp3", 196, 1.0)
    output = tmp_path / "with-bgm.mp4"
    result = compose_video([shot], output, bgm_path=bgm, width=360, height=640)
    assert output.is_file()
    assert result.duration_seconds >= 2.0


def test_compose_video_rejects_missing_inputs(tmp_path: Path) -> None:
    with pytest.raises(CompositionInputError):
        compose_video([], tmp_path / "x.mp4")
    with pytest.raises(CompositionInputError):
        compose_video(
            [CompositionShot(image_path=tmp_path / "nope.png", narration="缺图")],
            tmp_path / "x.mp4",
        )
