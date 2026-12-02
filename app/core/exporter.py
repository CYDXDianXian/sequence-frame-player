"""Asynchronous FFmpeg video/GIF export engine supporting range slicing and audio sync."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Optional

from PySide6.QtCore import QObject, QThread, Signal

from app.core.models import ExportConfig, FrameItem
from app.utils.paths import find_ffmpeg


FORMAT_SPECS: dict[str, dict[str, object]] = {
    "mp4": {
        "label": "MP4 (H.264 通用兼容)",
        "ext": ".mp4",
        "supports_alpha": False,
        "supports_audio": True,
    },
    "mov_prores4444": {
        "label": "MOV (ProRes 4444 透明通道)",
        "ext": ".mov",
        "supports_alpha": True,
        "supports_audio": True,
    },
    "webm": {
        "label": "WebM (VP9 可选透明)",
        "ext": ".webm",
        "supports_alpha": True,
        "supports_audio": True,
    },
    "gif": {
        "label": "GIF (高质量调色板动图)",
        "ext": ".gif",
        "supports_alpha": True,
        "supports_audio": False,
    },
}

H264_CRF_MAP = {
    "lossless": "14",
    "high": "18",
    "medium": "23",
    "compact": "28",
}

VP9_CRF_MAP = {
    "lossless": "15",
    "high": "24",
    "medium": "31",
    "compact": "38",
}


def _normalize_hex_color(hex_color: str) -> str:
    cleaned = hex_color.strip().lstrip("#")
    if re.fullmatch(r"[0-9a-fA-F]{6}", cleaned):
        return f"0x{cleaned.upper()}"
    return "0x000000"


def stage_frame_sequence(frames: list[FrameItem], staging_dir: Path) -> tuple[Path, str]:
    """Create sequential symlinks (with hardlink/copy fallback) for clean CFR FFmpeg image2 input."""
    if not frames:
        raise ValueError("导出区间内没有可用序列帧")

    ext = frames[0].path.suffix.lower() or ".png"
    for idx, frame in enumerate(frames, start=1):
        dst = staging_dir / f"frame_{idx:06d}{ext}"
        src = frame.path.resolve()
        try:
            os.symlink(src, dst)
        except OSError:
            try:
                os.link(src, dst)
            except OSError:
                shutil.copy2(src, dst)

    pattern_path = staging_dir / f"frame_%06d{ext}"
    return pattern_path, ext


def build_ffmpeg_command(config: ExportConfig, input_pattern: Path, ffmpeg_bin: str) -> list[str]:
    """Build complete FFmpeg command line for the chosen format, sub-range, and audio alignment."""
    fmt = config.format_id
    if fmt not in FORMAT_SPECS:
        raise ValueError(f"不支持的导出格式: {fmt}")

    total_frames = config.export_frame_count
    if total_frames <= 0:
        raise ValueError("导出帧数必须大于 0")

    fps = max(0.5, min(240.0, float(config.fps)))
    duration_sec = total_frames / fps
    bg_hex = _normalize_hex_color(config.bg_color_hex)

    cmd: list[str] = [
        ffmpeg_bin,
        "-y",
        "-hide_banner",
        "-loglevel",
        "info",
        "-progress",
        "pipe:1",
        "-nostats",
        "-framerate",
        f"{fps:.6f}",
        "-start_number",
        "1",
        "-i",
        str(input_pattern),
    ]

    include_audio = bool(
        config.audio_path
        and config.audio_path.is_file()
        and FORMAT_SPECS[fmt]["supports_audio"]
    )

    audio_start_sec = 0.0
    if include_audio and config.audio_path is not None:
        if config.audio_sync_mode == "timeline_sync":
            audio_start_sec = (config.in_index / fps) + config.audio_offset_sec
        else:
            audio_start_sec = config.audio_offset_sec

        if config.audio_loop:
            cmd.extend(["-stream_loop", "-1"])
        if audio_start_sec > 0.0:
            cmd.extend(["-ss", f"{audio_start_sec:.6f}"])
        cmd.extend(["-i", str(config.audio_path.resolve())])

    # Build video filter graph
    scale_filter = ""
    if config.scale_percent != 100:
        factor = max(25, min(200, int(config.scale_percent))) / 100.0
        scale_filter = f"scale=max(2\\,trunc(iw*{factor:.4f})):max(2\\,trunc(ih*{factor:.4f})):flags=lanczos"

    filter_parts: list[str] = []

    if fmt == "mp4":
        pre = f"{scale_filter}," if scale_filter else ""
        filter_parts.append(
            f"[0:v]{pre}pad=ceil(iw/2)*2:ceil(ih/2)*2:0:0:color=0x00000000,format=rgba,split[fg_a][fg_b];"
            f"[fg_a]format=rgb24,drawbox=x=0:y=0:w=iw:h=ih:color={bg_hex}:t=fill[bg];"
            f"[bg][fg_b]overlay=0:0:format=auto,format=yuv420p[vout]"
        )
    elif fmt == "mov_prores4444":
        if config.preserve_alpha:
            chain = f"{scale_filter},format=yuva444p10le" if scale_filter else "format=yuva444p10le"
            filter_parts.append(f"[0:v]{chain}[vout]")
        else:
            pre = f"{scale_filter}," if scale_filter else ""
            filter_parts.append(
                f"[0:v]{pre}format=rgba,split[fg_a][fg_b];"
                f"[fg_a]format=rgb24,drawbox=x=0:y=0:w=iw:h=ih:color={bg_hex}:t=fill[bg];"
                f"[bg][fg_b]overlay=0:0:format=auto,format=yuv422p10le[vout]"
            )
    elif fmt == "webm":
        pre = f"{scale_filter}," if scale_filter else ""
        if config.preserve_alpha:
            filter_parts.append(
                f"[0:v]{pre}pad=ceil(iw/2)*2:ceil(ih/2)*2:0:0:color=0x00000000,format=yuva420p[vout]"
            )
        else:
            filter_parts.append(
                f"[0:v]{pre}pad=ceil(iw/2)*2:ceil(ih/2)*2:0:0:color=0x00000000,format=rgba,split[fg_a][fg_b];"
                f"[fg_a]format=rgb24,drawbox=x=0:y=0:w=iw:h=ih:color={bg_hex}:t=fill[bg];"
                f"[bg][fg_b]overlay=0:0:format=auto,format=yuv420p[vout]"
            )
    elif fmt == "gif":
        pre = f"{scale_filter}," if scale_filter else ""
        if config.preserve_alpha:
            filter_parts.append(
                f"[0:v]{pre}format=rgba,split[s0][s1];"
                f"[s0]palettegen=reserve_transparent=1:stats_mode=diff[p];"
                f"[s1][p]paletteuse=dither=bayer:bayer_scale=5:alpha_threshold=128[vout]"
            )
        else:
            filter_parts.append(
                f"[0:v]{pre}format=rgba,split[fg_a][fg_b];"
                f"[fg_a]format=rgb24,drawbox=x=0:y=0:w=iw:h=ih:color={bg_hex}:t=fill[bg];"
                f"[bg][fg_b]overlay=0:0:format=auto,split[s0][s1];"
                f"[s0]palettegen=reserve_transparent=0:stats_mode=diff[p];"
                f"[s1][p]paletteuse=dither=bayer:bayer_scale=5[vout]"
            )

    # Audio filter graph (delay / volume / exact duration trim)
    if include_audio:
        a_filters: list[str] = []
        if audio_start_sec < 0.0:
            delay_ms = int(round(abs(audio_start_sec) * 1000))
            if delay_ms > 0:
                a_filters.append(f"adelay={delay_ms}:all=1")
        if abs(config.audio_volume - 1.0) > 0.01:
            a_filters.append(f"volume={max(0.0, min(2.0, config.audio_volume)):.3f}")
        a_filters.append(f"atrim=duration={duration_sec:.6f}")
        a_filters.append("asetpts=PTS-STARTPTS")
        filter_parts.append(f"[1:a]{','.join(a_filters)}[aout]")

    cmd.extend(["-filter_complex", ";".join(filter_parts)])
    cmd.extend(["-map", "[vout]"])
    if include_audio:
        cmd.extend(["-map", "[aout]"])

    # Codec options per format
    if fmt == "mp4":
        crf = H264_CRF_MAP.get(config.quality_preset, "18")
        cmd.extend(
            [
                "-c:v",
                "libx264",
                "-preset",
                "medium",
                "-crf",
                crf,
                "-pix_fmt",
                "yuv420p",
                "-movflags",
                "+faststart",
            ]
        )
        if include_audio:
            cmd.extend(["-c:a", "aac", "-b:a", "192k"])
    elif fmt == "mov_prores4444":
        if config.preserve_alpha:
            cmd.extend(["-c:v", "prores_ks", "-profile:v", "4", "-pix_fmt", "yuva444p10le"])
        else:
            cmd.extend(["-c:v", "prores_ks", "-profile:v", "3", "-pix_fmt", "yuv422p10le"])
        if include_audio:
            cmd.extend(["-c:a", "pcm_s16le"])
    elif fmt == "webm":
        crf = VP9_CRF_MAP.get(config.quality_preset, "24")
        cmd.extend(["-c:v", "libvpx-vp9", "-b:v", "0", "-crf", crf])
        if config.preserve_alpha:
            cmd.extend(["-pix_fmt", "yuva420p", "-auto-alt-ref", "0"])
        else:
            cmd.extend(["-pix_fmt", "yuv420p"])
        if include_audio:
            cmd.extend(["-c:a", "libopus", "-b:a", "160k"])
    elif fmt == "gif":
        cmd.extend(["-loop", "0"])

    cmd.extend(["-r", f"{fps:.6f}", "-t", f"{duration_sec:.6f}", str(config.output_path)])
    return cmd


class ExportWorker(QThread):
    """Runs FFmpeg export in a background thread with real-time progress and cancellation."""

    progress_changed = Signal(int, int, float)  # current_frame, total_frames, elapsed_sec
    log_line = Signal(str)
    command_ready = Signal(str)
    finished_ok = Signal(Path)
    failed = Signal(str)
    cancelled = Signal()

    def __init__(self, config: ExportConfig, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self._config = config
        self._cancel_requested = False
        self._process: Optional[subprocess.Popen[str]] = None

    def request_cancel(self) -> None:
        self._cancel_requested = True
        proc = self._process
        if proc and proc.poll() is None:
            try:
                proc.terminate()
            except OSError:
                pass

    def run(self) -> None:
        ffmpeg_bin = find_ffmpeg()
        if not ffmpeg_bin:
            self.failed.emit("未检测到 FFmpeg，请先安装 FFmpeg（例如 macOS: brew install ffmpeg）。")
            return

        selected = self._config.selected_frames
        total_frames = len(selected)
        if total_frames <= 0:
            self.failed.emit("导出帧区间为空。")
            return

        self._config.output_path.parent.mkdir(parents=True, exist_ok=True)
        start_time = time.monotonic()

        try:
            with tempfile.TemporaryDirectory(prefix="seq_export_") as tmp_dir:
                pattern_path, _ext = stage_frame_sequence(selected, Path(tmp_dir))
                cmd = build_ffmpeg_command(self._config, pattern_path, ffmpeg_bin)
                self.command_ready.emit(" ".join(cmd))

                self._process = subprocess.Popen(
                    cmd,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                    bufsize=1,
                )

                assert self._process.stdout is not None
                assert self._process.stderr is not None

                stderr_lines: list[str] = []

                # Read stderr in a lightweight helper thread so pipe never deadlocks
                import threading

                def _drain_stderr() -> None:
                    assert self._process is not None and self._process.stderr is not None
                    for line in self._process.stderr:
                        stripped = line.rstrip()
                        if stripped:
                            stderr_lines.append(stripped)
                            self.log_line.emit(stripped)

                err_thread = threading.Thread(target=_drain_stderr, daemon=True)
                err_thread.start()

                current_frame = 0
                for raw_line in self._process.stdout:
                    line = raw_line.strip()
                    if line.startswith("frame="):
                        val = line.split("=", 1)[1].strip()
                        if val.isdigit():
                            current_frame = min(total_frames, int(val))
                            self.progress_changed.emit(current_frame, total_frames, time.monotonic() - start_time)
                    elif line == "progress=end":
                        self.progress_changed.emit(total_frames, total_frames, time.monotonic() - start_time)

                retcode = self._process.wait()
                err_thread.join(timeout=2.0)

                if self._cancel_requested:
                    self._cleanup_partial_output()
                    self.cancelled.emit()
                    return

                if retcode != 0:
                    self._cleanup_partial_output()
                    tail = "\n".join(stderr_lines[-8:]) if stderr_lines else f"退出码 {retcode}"
                    self.failed.emit(f"FFmpeg 导出失败:\n{tail}")
                    return

                self.progress_changed.emit(total_frames, total_frames, time.monotonic() - start_time)
                self.finished_ok.emit(self._config.output_path)
        except Exception as exc:
            self._cleanup_partial_output()
            self.failed.emit(f"导出过程发生异常: {exc}")

    def _cleanup_partial_output(self) -> None:
        try:
            if self._config.output_path.exists():
                self._config.output_path.unlink()
        except OSError:
            pass
