"""Unit tests for smart single-frame-to-sequence detection."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from PySide6.QtGui import QColor, QImage

from app.core.sequence_detector import (
    detect_from_dropped_paths,
    detect_sequences_from_file,
    detect_sequences_in_directory,
)


def _write_dummy_png(path: Path, width: int = 32, height: int = 24, alpha: bool = True) -> None:
    fmt = QImage.Format.Format_ARGB32 if alpha else QImage.Format.Format_RGB32
    img = QImage(width, height, fmt)
    img.fill(QColor(255, 80, 40, 180 if alpha else 255))
    assert img.save(str(path), "PNG")


class TestSequenceDetector(unittest.TestCase):
    def test_single_frame_detects_padded_sequence_with_multi_digits(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            for n in range(10, 16):
                _write_dummy_png(d / f"ep02_sc15_v3_{n:04d}.png")
            # Drop a middle frame
            seed = d / "ep02_sc15_v3_0013.png"
            seq, all_seqs = detect_sequences_from_file(seed)
            self.assertEqual(len(all_seqs), 1)
            self.assertEqual(seq.frame_count, 6)
            self.assertEqual([f.frame_number for f in seq.frames], [10, 11, 12, 13, 14, 15])
            self.assertEqual(seq.pattern_name, "ep02_sc15_v3_####.png")
            self.assertEqual(seq.missing_frames, [])
            self.assertEqual((seq.width, seq.height), (32, 24))
            self.assertTrue(seq.has_alpha)

    def test_unpadded_natural_numeric_order(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            for n in [1, 2, 9, 10, 11, 100]:
                _write_dummy_png(d / f"frame_{n}.png")
            seq, _ = detect_sequences_from_file(d / "frame_10.png")
            self.assertEqual([f.frame_number for f in seq.frames], [1, 2, 9, 10, 11, 100])

    def test_missing_frames_detection_and_gap_fill(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            for n in [1, 2, 3, 4, 6, 7, 9]:
                _write_dummy_png(d / f"run_{n:03d}.png")
            seq, _ = detect_sequences_from_file(d / "run_001.png")
            self.assertEqual(seq.missing_frames, [5, 8])
            filled = seq.build_gap_filled_frames()
            self.assertEqual(len(filled), 9)
            self.assertTrue(filled[4].is_placeholder)  # frame 5
            self.assertEqual(filled[4].path, (d / "run_004.png").resolve())
            self.assertTrue(filled[7].is_placeholder)  # frame 8
            self.assertEqual(filled[7].path, (d / "run_007.png").resolve())

    def test_multiple_sequences_in_same_directory_and_suffix_disambiguation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            for n in range(1, 6):
                _write_dummy_png(d / f"render_{n:04d}_2k.png")
            for n in range(1, 4):
                _write_dummy_png(d / f"fx_{n:03d}.png")
            all_seqs = detect_sequences_in_directory(d)
            self.assertEqual(len(all_seqs), 2)
            # Drop a frame from the 2k-suffixed sequence: must detect varying 0001..0005, not fixed '2'
            seq, _ = detect_sequences_from_file(d / "render_0003_2k.png")
            self.assertEqual(seq.frame_count, 5)
            self.assertEqual(seq.pattern_name, "render_####_2k.png")

    def test_dropped_audio_and_single_frame(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            for n in range(1, 4):
                _write_dummy_png(d / f"shot_{n:02d}.png")
            audio = d / "bgm.wav"
            audio.write_bytes(b"RIFF0000WAVE")
            seq, all_seqs, found_audio = detect_from_dropped_paths([d / "shot_02.png", audio])
            self.assertIsNotNone(seq)
            assert seq is not None
            self.assertEqual(seq.frame_count, 3)
            self.assertEqual(len(all_seqs), 1)
            self.assertEqual(found_audio, audio.resolve())


if __name__ == "__main__":
    unittest.main()
