"""End-to-end FFmpeg export tests across MP4, ProRes 4444 MOV, WebM, and GIF with sub-range and audio."""

from __future__ import annotations

import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QImage, QPainter

from app.core.exporter import build_ffmpeg_command, stage_frame_sequence
from app.core.models import ExportConfig, FrameItem
from app.utils.paths import find_ffmpeg, find_ffprobe


def _create_test_sequence(directory: Path, count: int = 30, width: int = 321, height: int = 241) -> list[FrameItem]:
    """Generate transparent PNG sequence with deliberately odd dimensions (321x241) to test even-pad filter."""
    frames: list[FrameItem] = []
    for i in range(count):
        path = directory / f"anim_{i + 1:04d}.png"
        img = QImage(width, height, QImage.Format.Format_ARGB32)
        img.fill(Qt.GlobalColor.transparent)
        p = QPainter(img)
        p.fillRect(20 + i * 5, 40, 80, 80, QColor(59, 130, 246, 220))
        p.end()
        assert img.save(str(path), "PNG")
        frames.append(FrameItem(path=path, frame_number=i + 1, index=i))
    return frames


def _create_test_audio(path: Path, ffmpeg_bin: str, duration_sec: float = 2.5) -> None:
    proc = subprocess.run(
        [
            ffmpeg_bin,
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            f"sine=frequency=440:duration={duration_sec}",
            str(path),
        ],
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, proc.stderr


def _ffprobe_json(ffprobe_bin: str, media_path: Path) -> dict:
    proc = subprocess.run(
        [
            ffprobe_bin,
            "-v",
            "error",
            "-count_frames",
            "-show_streams",
            "-show_format",
            "-of",
            "json",
            str(media_path),
        ],
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, proc.stderr
    return json.loads(proc.stdout)


@unittest.skipUnless(find_ffmpeg() and find_ffprobe(), "FFmpeg/FFprobe not installed")
class TestVideoExporter(unittest.TestCase):
    def setUp(self) -> None:
        self.ffmpeg = find_ffmpeg()
        self.ffprobe = find_ffprobe()
        assert self.ffmpeg and self.ffprobe
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.frames = _create_test_sequence(self.root, count=30, width=321, height=241)
        self.audio_path = self.root / "tone.wav"
        _create_test_audio(self.audio_path, self.ffmpeg, duration_sec=2.5)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def _run_export(self, config: ExportConfig) -> dict:
        assert self.ffmpeg and self.ffprobe
        with tempfile.TemporaryDirectory() as staging:
            pattern, _ext = stage_frame_sequence(config.selected_frames, Path(staging))
            cmd = build_ffmpeg_command(config, pattern, self.ffmpeg)
            proc = subprocess.run(cmd, capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, f"FFmpeg failed:\n{proc.stderr}")
            self.assertTrue(config.output_path.exists())
            return _ffprobe_json(self.ffprobe, config.output_path)

    def test_export_subrange_mp4_with_audio_fit_range(self) -> None:
        # Export frames 5..19 (15 frames at 15fps => 1.00s) with matte background & audio
        out = self.root / "sub_fit.mp4"
        cfg = ExportConfig(
            output_path=out,
            frames=self.frames,
            in_index=5,
            out_index=19,
            fps=15.0,
            format_id="mp4",
            quality_preset="high",
            bg_color_hex="#1E293B",
            audio_path=self.audio_path,
            audio_sync_mode="fit_range",
        )
        info = self._run_export(cfg)
        v_streams = [s for s in info["streams"] if s["codec_type"] == "video"]
        a_streams = [s for s in info["streams"] if s["codec_type"] == "audio"]
        self.assertEqual(len(v_streams), 1)
        self.assertEqual(len(a_streams), 1)
        self.assertEqual(v_streams[0]["codec_name"], "h264")
        self.assertEqual(int(v_streams[0]["nb_read_frames"]), 15)
        # Odd 321x241 padded to even 322x242
        self.assertEqual(v_streams[0]["width"], 322)
        self.assertEqual(v_streams[0]["height"], 242)
        self.assertAlmostEqual(float(info["format"]["duration"]), 1.0, delta=0.12)

    def test_export_subrange_prores4444_alpha_timeline_sync(self) -> None:
        out = self.root / "sub_alpha.mov"
        cfg = ExportConfig(
            output_path=out,
            frames=self.frames,
            in_index=10,
            out_index=24,
            fps=25.0,
            format_id="mov_prores4444",
            preserve_alpha=True,
            audio_path=self.audio_path,
            audio_sync_mode="timeline_sync",
        )
        info = self._run_export(cfg)
        v_streams = [s for s in info["streams"] if s["codec_type"] == "video"]
        a_streams = [s for s in info["streams"] if s["codec_type"] == "audio"]
        self.assertEqual(len(v_streams), 1)
        self.assertEqual(len(a_streams), 1)
        self.assertEqual(v_streams[0]["codec_name"], "prores")
        self.assertTrue(v_streams[0]["pix_fmt"].startswith("yuva444p"), v_streams[0]["pix_fmt"])
        self.assertEqual(int(v_streams[0]["nb_read_frames"]), 15)

    def test_export_subrange_webm_vp9_alpha(self) -> None:
        out = self.root / "sub_vp9.webm"
        cfg = ExportConfig(
            output_path=out,
            frames=self.frames,
            in_index=0,
            out_index=9,
            fps=10.0,
            format_id="webm",
            preserve_alpha=True,
            audio_path=self.audio_path,
            audio_sync_mode="fit_range",
        )
        info = self._run_export(cfg)
        v_streams = [s for s in info["streams"] if s["codec_type"] == "video"]
        a_streams = [s for s in info["streams"] if s["codec_type"] == "audio"]
        self.assertEqual(len(v_streams), 1)
        self.assertEqual(len(a_streams), 1)
        self.assertEqual(v_streams[0]["codec_name"], "vp9")
        self.assertEqual(int(v_streams[0]["nb_read_frames"]), 10)

    def test_export_subrange_gif_transparent(self) -> None:
        out = self.root / "sub.gif"
        cfg = ExportConfig(
            output_path=out,
            frames=self.frames,
            in_index=4,
            out_index=13,
            fps=12.0,
            format_id="gif",
            preserve_alpha=True,
        )
        info = self._run_export(cfg)
        v_streams = [s for s in info["streams"] if s["codec_type"] == "video"]
        self.assertEqual(len(v_streams), 1)
        self.assertEqual(v_streams[0]["codec_name"], "gif")
        self.assertEqual(int(v_streams[0]["nb_read_frames"]), 10)


if __name__ == "__main__":
    unittest.main()
