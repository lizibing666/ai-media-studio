"""Compose a vertical MP4 from shot images, voiceovers, subtitles and BGM.

This module is deliberately database-free: callers resolve shot assets to
local paths, and this service only runs ffprobe/ffmpeg.  That keeps the
rendering rules unit-testable with generated media and no paid provider.
"""

from __future__ import annotations

import math
import re
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

DEFAULT_WIDTH = 1080
DEFAULT_HEIGHT = 1920
DEFAULT_FPS = 30
_SUBTITLE_FONT = "Noto Sans CJK SC"
_SENTENCE_RE = re.compile(r"[^。！？!?；;\n]+[。！？!?；;]?")


class CompositionError(Exception):
    """Rendering failed; the message is safe to store on the job."""

    code = "composition_failed"


class CompositionInputError(CompositionError):
    code = "composition_input_invalid"


@dataclass(frozen=True)
class CompositionShot:
    image_path: Path
    narration: str
    audio_path: Path | None = None
    duration_seconds: float | None = None


@dataclass(frozen=True)
class CompositionResult:
    output_path: Path
    duration_seconds: float
    width: int
    height: int
    shot_count: int


def probe_duration_seconds(path: Path) -> float:
    """Return media duration via ffprobe, raising CompositionError on failure."""
    try:
        completed = subprocess.run(
            [
                "ffprobe",
                "-v",
                "error",
                "-show_entries",
                "format=duration",
                "-of",
                "default=noprint_wrappers=1:nokey=1",
                str(path),
            ],
            check=True,
            capture_output=True,
            text=True,
            timeout=30,
        )
        return float(completed.stdout.strip())
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        raise CompositionError(f"无法读取媒体时长：{path.name}") from exc


def split_subtitle_cues(narration: str) -> list[str]:
    """Split narration into subtitle-sized cues on sentence punctuation."""
    text = " ".join(narration.split())
    if not text:
        return []
    cues: list[str] = []
    for match in _SENTENCE_RE.finditer(text):
        piece = match.group(0).strip()
        if not piece:
            continue
        # Very long sentences still need wrapping into readable cues.
        while len(piece) > 24:
            cut = max(piece.rfind(mark, 8, 25) for mark in "，、：")
            if cut < 8:
                cut = 24
            else:
                cut += 1
            cues.append(piece[:cut].strip())
            piece = piece[cut:].strip()
        if piece:
            cues.append(piece)
    return cues or [text]


def build_ass_subtitles(
    segments: list[tuple[float, float, str]],
    *,
    width: int = DEFAULT_WIDTH,
    height: int = DEFAULT_HEIGHT,
) -> str:
    """Build an ASS document from (start, duration, narration) segments.

    Cues inside one shot share the shot duration in proportion to their
    character count, which tracks speech pacing closely enough for burned-in
    captions without word-level timestamps from the TTS provider.
    """
    lines = [
        "[Script Info]",
        "ScriptType: v4.00+",
        f"PlayResX: {width}",
        f"PlayResY: {height}",
        "WrapStyle: 0",
        "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, "
        "OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, "
        "ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
        "Alignment, MarginL, MarginR, MarginV, Encoding",
        f"Style: Default,{_SUBTITLE_FONT},54,&H00FFFFFF,&H0000FFFF,"
        "&H00000000,&H96000000,-1,0,0,0,100,100,0,0,1,4,1,2,64,64,150,1",
        "",
        "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]
    for start, duration, narration in segments:
        cues = split_subtitle_cues(narration)
        if not cues or duration <= 0:
            continue
        weights = [max(len(cue), 1) for cue in cues]
        total_weight = sum(weights)
        cursor = start
        for index, cue in enumerate(cues):
            cue_duration = duration * weights[index] / total_weight
            end = start + duration if index == len(cues) - 1 else cursor + cue_duration
            text = cue.replace("\\", "\\\\").replace("{", "\\{").replace("}", "\\}")
            lines.append(
                f"Dialogue: 0,{_ass_time(cursor)},{_ass_time(end)},Default,,0,0,0,,{text}"
            )
            cursor = end
    return "\n".join(lines) + "\n"


def compose_video(
    shots: list[CompositionShot],
    output_path: Path,
    *,
    bgm_path: Path | None = None,
    width: int = DEFAULT_WIDTH,
    height: int = DEFAULT_HEIGHT,
    fps: int = DEFAULT_FPS,
    timeout_seconds: int = 1800,
) -> CompositionResult:
    """Render shots into one vertical MP4 with Ken Burns motion and captions.

    Each shot lasts as long as its voiceover (plus a small tail) or its
    planned duration when no audio exists.  Voiceovers are concatenated and
    loudness-normalised; optional BGM loops underneath with sidechain
    ducking so narration stays intelligible.
    """
    if not shots:
        raise CompositionInputError("没有可合成的镜头。")
    for shot in shots:
        if not shot.image_path.is_file():
            raise CompositionInputError(f"镜头图片不存在：{shot.image_path.name}")
        if shot.audio_path is not None and not shot.audio_path.is_file():
            raise CompositionInputError(f"镜头配音不存在：{shot.audio_path.name}")
    if bgm_path is not None and not bgm_path.is_file():
        raise CompositionInputError(f"背景音乐不存在：{bgm_path.name}")

    durations: list[float] = []
    for shot in shots:
        if shot.audio_path is not None:
            durations.append(max(probe_duration_seconds(shot.audio_path) + 0.2, 0.6))
        else:
            durations.append(max(float(shot.duration_seconds or 3.0), 0.6))
    total_duration = sum(durations)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="ai-media-compose-") as tmp:
        subtitle_path = Path(tmp) / "subtitles.ass"
        segments: list[tuple[float, float, str]] = []
        cursor = 0.0
        for shot, duration in zip(shots, durations, strict=True):
            segments.append((cursor, duration, shot.narration))
            cursor += duration
        subtitle_path.write_text(
            build_ass_subtitles(segments, width=width, height=height),
            encoding="utf-8",
        )
        command = _ffmpeg_command(
            shots,
            durations,
            output_path,
            subtitle_path=subtitle_path,
            bgm_path=bgm_path,
            width=width,
            height=height,
            fps=fps,
        )
        try:
            completed = subprocess.run(
                command,
                capture_output=True,
                text=True,
                timeout=timeout_seconds,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise CompositionError("FFmpeg 合成启动失败或超时。") from exc
        if completed.returncode != 0 or not output_path.is_file():
            tail = (completed.stderr or "").strip().splitlines()[-3:]
            detail = "；".join(tail) if tail else "未知错误"
            raise CompositionError(f"FFmpeg 合成失败：{detail[:400]}")

    return CompositionResult(
        output_path=output_path,
        duration_seconds=probe_duration_seconds(output_path),
        width=width,
        height=height,
        shot_count=len(shots),
    )


def _ffmpeg_command(
    shots: list[CompositionShot],
    durations: list[float],
    output_path: Path,
    *,
    subtitle_path: Path,
    bgm_path: Path | None,
    width: int,
    height: int,
    fps: int,
) -> list[str]:
    command: list[str] = ["ffmpeg", "-y", "-v", "error"]
    for shot, duration in zip(shots, durations, strict=True):
        command += ["-loop", "1", "-t", f"{duration:.3f}", "-i", str(shot.image_path)]
    audio_start = len(shots)
    for shot in shots:
        if shot.audio_path is not None:
            command += ["-i", str(shot.audio_path)]
        else:
            command += [
                "-f",
                "lavfi",
                "-t",
                "1",
                "-i",
                "anullsrc=channel_layout=stereo:sample_rate=48000",
            ]
    bgm_index: int | None = None
    if bgm_path is not None:
        bgm_index = audio_start + len(shots)
        command += ["-stream_loop", "-1", "-i", str(bgm_path)]

    filters: list[str] = []
    for index, duration in enumerate(durations):
        frames = max(int(round(duration * fps)), 1)
        # Alternate slow zoom-in / zoom-out so consecutive shots feel alive
        # without motion sickness.  Pre-scale above output size so zoompan
        # has pixels to move through instead of upscaling a small crop.
        if index % 2 == 0:
            zoom = f"min(1+0.10*on/{frames},1.10)"
        else:
            zoom = f"max(1.10-0.10*on/{frames},1.0)"
        filters.append(
            f"[{index}:v]scale={width * 3 // 2}:{height * 3 // 2}:"
            "force_original_aspect_ratio=increase,"
            f"crop={width * 3 // 2}:{height * 3 // 2},"
            f"zoompan=z='{zoom}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'"
            f":d={frames}:s={width}x{height}:fps={fps},"
            f"trim=duration={duration:.3f},setpts=PTS-STARTPTS,setsar=1,format=yuv420p[v{index}]"
        )
        filters.append(
            f"[{audio_start + index}:a]aresample=48000,"
            f"apad,atrim=0:{duration:.3f},asetpts=PTS-STARTPTS[a{index}]"
        )
    video_labels = "".join(f"[v{index}]" for index in range(len(shots)))
    audio_labels = "".join(f"[a{index}]" for index in range(len(shots)))
    filters.append(f"{video_labels}concat=n={len(shots)}:v=1:a=0[vcat]")
    filters.append(f"{audio_labels}concat=n={len(shots)}:v=0:a=1[voice]")
    escaped_subtitles = _escape_filter_path(subtitle_path)
    filters.append(f"[vcat]subtitles=filename='{escaped_subtitles}'[vout]")
    if bgm_index is None:
        filters.append("[voice]loudnorm=I=-14:TP=-1.5:LRA=11[aout]")
    else:
        total = sum(durations)
        filters.append(
            f"[{bgm_index}:a]aresample=48000,atrim=0:{total:.3f},"
            "asetpts=PTS-STARTPTS,volume=0.35[bgm]"
        )
        # Split the voice: one copy ducks the BGM via sidechain, the other
        # is what the listener hears.
        filters.append("[voice]asplit=2[voice_main][voice_key]")
        filters.append(
            "[bgm][voice_key]sidechaincompress=threshold=0.02:ratio=8:"
            "attack=20:release=300[bgm_ducked]"
        )
        filters.append(
            "[voice_main][bgm_ducked]amix=inputs=2:duration=first:"
            "dropout_transition=0,loudnorm=I=-14:TP=-1.5:LRA=11[aout]"
        )

    command += [
        "-filter_complex",
        ";".join(filters),
        "-map",
        "[vout]",
        "-map",
        "[aout]",
        "-c:v",
        "libx264",
        "-preset",
        "medium",
        "-crf",
        "20",
        "-r",
        str(fps),
        "-c:a",
        "aac",
        "-b:a",
        "160k",
        "-ar",
        "48000",
        "-movflags",
        "+faststart",
        str(output_path),
    ]
    return command


def _escape_filter_path(path: Path) -> str:
    return (
        str(path)
        .replace("\\", "\\\\")
        .replace(":", "\\:")
        .replace("'", "\\'")
        .replace("[", "\\[")
        .replace("]", "\\]")
    )


def _ass_time(seconds: float) -> str:
    seconds = max(seconds, 0.0)
    hours = int(seconds // 3600)
    minutes = int((seconds % 3600) // 60)
    whole = int(math.floor(seconds % 60))
    centiseconds = int(round((seconds - math.floor(seconds)) * 100))
    if centiseconds == 100:
        centiseconds = 0
        whole += 1
    return f"{hours}:{minutes:02d}:{whole:02d}.{centiseconds:02d}"
