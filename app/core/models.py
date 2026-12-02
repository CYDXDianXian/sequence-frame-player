"""Core data models for sequence detection, audio tracks, and video export."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional


SUPPORTED_IMAGE_EXTS: frozenset[str] = frozenset(
    {
        ".png",
        ".jpg",
        ".jpeg",
        ".webp",
        ".bmp",
        ".tif",
        ".tiff",
        ".tga",
        ".gif",
    }
)

SUPPORTED_AUDIO_EXTS: frozenset[str] = frozenset(
    {
        ".mp3",
        ".wav",
        ".m4a",
        ".aac",
        ".flac",
        ".ogg",
        ".opus",
    }
)


@dataclass(frozen=True)
class FrameItem:
    """Single frame entry inside a detected sequence."""

    path: Path
    frame_number: int
    index: int
    is_placeholder: bool = False  # True when filling a missing frame gap by holding previous frame


@dataclass
class SequenceInfo:
    """Metadata and frame list of a detected image sequence."""

    directory: Path
    pattern_name: str  # e.g., "walk_####.png"
    prefix: str
    suffix: str
    extension: str
    padding: int
    frames: list[FrameItem]
    missing_frames: list[int] = field(default_factory=list)
    width: int = 0
    height: int = 0
    has_alpha: bool = False

    @property
    def frame_count(self) -> int:
        return len(self.frames)

    @property
    def start_number(self) -> int:
        return self.frames[0].frame_number if self.frames else 0

    @property
    def end_number(self) -> int:
        return self.frames[-1].frame_number if self.frames else 0

    def display_label(self) -> str:
        if not self.frames:
            return self.pattern_name
        if self.frame_count == 1:
            return f"{self.pattern_name} (1 帧)"
        return f"{self.pattern_name} ({self.start_number}–{self.end_number}, 共 {self.frame_count} 帧)"

    def build_gap_filled_frames(self) -> list[FrameItem]:
        """Return a timeline where missing frame numbers hold the previous valid frame."""
        if not self.frames or not self.missing_frames:
            return list(self.frames)
        by_num = {f.frame_number: f for f in self.frames}
        result: list[FrameItem] = []
        last_valid = self.frames[0]
        logical_idx = 0
        for num in range(self.start_number, self.end_number + 1):
            if num in by_num:
                orig = by_num[num]
                last_valid = orig
                result.append(FrameItem(path=orig.path, frame_number=num, index=logical_idx, is_placeholder=False))
            else:
                result.append(FrameItem(path=last_valid.path, frame_number=num, index=logical_idx, is_placeholder=True))
            logical_idx += 1
        return result


@dataclass
class AudioTrackInfo:
    """Loaded audio track metadata and normalized waveform peaks."""

    path: Path
    duration_sec: float = 0.0
    sample_rate: int = 44100
    channels: int = 2
    codec_name: str = ""
    peaks: list[float] = field(default_factory=list)


@dataclass
class ExportConfig:
    """Configuration for exporting a sequence sub-range to video/GIF."""

    output_path: Path
    frames: list[FrameItem]
    in_index: int
    out_index: int
    fps: float
    format_id: str = "mp4"  # "mp4" | "mov_prores4444" | "webm" | "gif"
    quality_preset: str = "high"  # "lossless" | "high" | "medium" | "compact"
    scale_percent: int = 100  # 25..200
    preserve_alpha: bool = True  # Used for mov_prores4444 / webm / gif
    bg_color_hex: str = "#000000"  # Matte background color for non-alpha mp4 / non-alpha webm
    audio_path: Optional[Path] = None
    audio_sync_mode: str = "fit_range"  # "fit_range" | "timeline_sync"
    audio_offset_sec: float = 0.0
    audio_volume: float = 1.0
    audio_loop: bool = False

    @property
    def selected_frames(self) -> list[FrameItem]:
        start = max(0, min(self.in_index, len(self.frames) - 1))
        end = max(start, min(self.out_index, len(self.frames) - 1))
        return self.frames[start : end + 1]

    @property
    def export_frame_count(self) -> int:
        return len(self.selected_frames)

    @property
    def export_duration_sec(self) -> float:
        if self.fps <= 0:
            return 0.0
        return self.export_frame_count / self.fps
