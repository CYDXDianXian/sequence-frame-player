"""Offscreen GUI smoke test verifying MainWindow initialization, sequence loading, and controls."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtGui import QColor, QImage
from PySide6.QtWidgets import QApplication

from app.ui.main_window import MainWindow


class TestMainWindowSmoke(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def test_load_single_frame_set_fps_range_and_view_modes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            for i in range(1, 13):
                img = QImage(64, 48, QImage.Format.Format_ARGB32)
                img.fill(QColor(20 * i % 255, 140, 220, 200))
                assert img.save(str(d / f"walk_{i:04d}.png"), "PNG")

            win = MainWindow(initial_paths=[d / "walk_0005.png"])
            win.show()
            self.app.processEvents()

            self.assertEqual(win._playback.frame_count, 12)
            self.assertEqual(win._playback.in_index, 0)
            self.assertEqual(win._playback.out_index, 11)

            # Set arbitrary custom FPS & sub-range
            win.inspector.set_fps_value(23.976, emit=True)
            self.assertAlmostEqual(win._playback.fps, 23.976, places=3)

            win._playback.set_range(2, 9)
            self.assertEqual(win.inspector.in_spin.value(), 3)
            self.assertEqual(win.inspector.out_spin.value(), 10)

            # Toggle onion skin, alpha channel, pixel-art mode, and snapshot rendering
            win.inspector.onion_check.setChecked(True)
            win.inspector.channel_combo.setCurrentIndex(2)  # Alpha
            win.inspector.pixel_art_check.setChecked(True)
            win._playback.seek(5)
            self.app.processEvents()

            snap = win.canvas.render_composited_snapshot()
            self.assertIsNotNone(snap)
            assert snap is not None
            self.assertEqual((snap.width(), snap.height()), (64, 48))

            self.assertFalse(win.windowIcon().isNull())

            win.close()

    def test_multiplatform_icon_assets_exist_and_valid(self) -> None:
        from app.utils.paths import get_app_icon_path, get_resource_dir

        icon_dir = get_resource_dir() / "assets" / "icons"
        for filename in ("app_icon.icns", "app_icon.ico", "app_icon.png", "app_icon_512.png", "app_icon_256.png", "app_icon_macos.png"):
            p = icon_dir / filename
            self.assertTrue(p.is_file() and p.stat().st_size > 1024, f"Missing or invalid icon: {p}")

        # Verify ICO header (reserved=0, type=1, 7 embedded resolutions)
        import struct

        ico_bytes = (icon_dir / "app_icon.ico").read_bytes()
        reserved, ico_type, count = struct.unpack("<HHH", ico_bytes[:6])
        self.assertEqual((reserved, ico_type, count), (0, 1, 7))

        # Verify ICNS magic header
        icns_bytes = (icon_dir / "app_icon.icns").read_bytes()
        self.assertEqual(icns_bytes[:4], b"icns")

        resolved = get_app_icon_path()
        self.assertIsNotNone(resolved)


if __name__ == "__main__":
    unittest.main()
