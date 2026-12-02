"""Build multi-platform app icon assets (.icns, .ico, .png) from a master artwork image."""

from __future__ import annotations

import os
import platform
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QBuffer, QIODevice, QRectF, Qt
from PySide6.QtGui import QColor, QGuiApplication, QImage, QPainter, QPainterPath


def _find_squircle_bbox(img: QImage, threshold: int = 230) -> tuple[int, int, int, int]:
    """Find tight bounding box of the non-white icon body."""
    rgb = img.convertToFormat(QImage.Format.Format_RGB32)
    w, h = rgb.width(), rgb.height()
    min_x, min_y = w, h
    max_x, max_y = 0, 0
    for y in range(h):
        for x in range(w):
            c = rgb.pixelColor(x, y)
            if c.red() < threshold or c.green() < threshold or c.blue() < threshold:
                if x < min_x:
                    min_x = x
                if x > max_x:
                    max_x = x
                if y < min_y:
                    min_y = y
                if y > max_y:
                    max_y = y
    if max_x <= min_x or max_y <= min_y:
        return 0, 0, w, h
    # Trim 3px inward to completely remove any light anti-aliasing fringe from the white JPG backdrop
    inset = 3
    return min_x + inset, min_y + inset, max_x - inset, max_y - inset


def _render_squircle_icon(cropped: QImage, canvas_size: int, body_ratio: float, add_shadow: bool) -> QImage:
    """Render cropped artwork clipped to a crisp anti-aliased squircle onto transparent canvas."""
    out = QImage(canvas_size, canvas_size, QImage.Format.Format_ARGB32_Premultiplied)
    out.fill(Qt.GlobalColor.transparent)

    body_size = canvas_size * body_ratio
    margin = (canvas_size - body_size) / 2.0
    body_rect = QRectF(margin, margin, body_size, body_size)
    radius = body_size * 0.2237  # Apple HIG continuous corner radius proportion

    p = QPainter(out)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

    if add_shadow:
        # Subtle multi-layer bottom drop shadow for macOS Dock depth
        for step, alpha in [(14, 18), (8, 28), (4, 38)]:
            shadow_rect = body_rect.adjusted(-step * 0.25, step * 0.55, step * 0.25, step * 0.95)
            sp = QPainterPath()
            sp.addRoundedRect(shadow_rect, radius, radius)
            p.fillPath(sp, QColor(0, 0, 0, alpha))

    clip_path = QPainterPath()
    clip_path.addRoundedRect(body_rect, radius, radius)
    p.save()
    p.setClipPath(clip_path)
    p.drawImage(body_rect, cropped)
    p.restore()

    # Crisp 1.5px subtle glass rim highlight so icon separates cleanly on both dark & light themes
    p.setPen(QColor(255, 255, 255, 34))
    p.drawPath(clip_path)
    p.end()
    return out


def _qimage_to_png_bytes(img: QImage) -> bytes:
    buf = QBuffer()
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    img.save(buf, "PNG")
    return bytes(buf.data())


def _write_windows_ico(master: QImage, output_ico: Path, sizes: tuple[int, ...] = (16, 24, 32, 48, 64, 128, 256)) -> None:
    """Write a multi-resolution Windows .ico file containing crisp 32-bit PNG frames."""
    png_blobs: list[tuple[int, bytes]] = []
    for sz in sizes:
        scaled = master.scaled(
            sz,
            sz,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        png_blobs.append((sz, _qimage_to_png_bytes(scaled)))

    count = len(png_blobs)
    header = struct.pack("<HHH", 0, 1, count)  # Reserved=0, Type=1 (ICO), Count
    entries = bytearray()
    offset = 6 + 16 * count
    payload = bytearray()

    for sz, blob in png_blobs:
        dim = 0 if sz >= 256 else sz
        entries.extend(struct.pack("<BBBBHHII", dim, dim, 0, 0, 1, 32, len(blob), offset))
        payload.extend(blob)
        offset += len(blob)

    output_ico.write_bytes(header + bytes(entries) + bytes(payload))


def _write_macos_icns(mac_master: QImage, output_icns: Path) -> None:
    """Generate native macOS .icns bundle using iconutil."""
    if platform.system() != "Darwin":
        print("Skipping .icns generation on non-macOS host.")
        return

    iconset_specs = [
        ("icon_16x16.png", 16),
        ("icon_16x16@2x.png", 32),
        ("icon_32x32.png", 32),
        ("icon_32x32@2x.png", 64),
        ("icon_128x128.png", 128),
        ("icon_128x128@2x.png", 256),
        ("icon_256x256.png", 256),
        ("icon_256x256@2x.png", 512),
        ("icon_512x512.png", 512),
        ("icon_512x512@2x.png", 1024),
    ]
    with tempfile.TemporaryDirectory(prefix="iconset_") as tmp:
        iconset_dir = Path(tmp) / "AppIcon.iconset"
        iconset_dir.mkdir(parents=True, exist_ok=True)
        for filename, sz in iconset_specs:
            scaled = mac_master.scaled(
                sz,
                sz,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            assert scaled.save(str(iconset_dir / filename), "PNG")

        proc = subprocess.run(
            ["iconutil", "-c", "icns", str(iconset_dir), "-o", str(output_icns)],
            capture_output=True,
            text=True,
        )
        if proc.returncode != 0:
            raise RuntimeError(f"iconutil failed: {proc.stderr}")


def build_all_icons(source_path: Path, out_dir: Path) -> None:
    app = QGuiApplication.instance() or QGuiApplication([])
    _ = app

    src = QImage(str(source_path))
    if src.isNull():
        raise FileNotFoundError(f"Failed to load source artwork: {source_path}")

    x0, y0, x1, y1 = _find_squircle_bbox(src)
    cropped = src.copy(x0, y0, x1 - x0 + 1, y1 - y0 + 1)

    out_dir.mkdir(parents=True, exist_ok=True)

    # Cross-platform / Windows / Linux / Qt icon (92% fill for sharp taskbar visibility)
    universal_master = _render_squircle_icon(cropped, canvas_size=1024, body_ratio=0.92, add_shadow=False)
    universal_master.save(str(out_dir / "app_icon.png"), "PNG")
    for sz in (512, 256):
        universal_master.scaled(
            sz,
            sz,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        ).save(str(out_dir / f"app_icon_{sz}.png"), "PNG")

    _write_windows_ico(universal_master, out_dir / "app_icon.ico")

    # macOS icon (Apple HIG ~81% body ratio with subtle Dock drop shadow)
    mac_master = _render_squircle_icon(cropped, canvas_size=1024, body_ratio=0.815, add_shadow=True)
    mac_master.save(str(out_dir / "app_icon_macos.png"), "PNG")
    _write_macos_icns(mac_master, out_dir / "app_icon.icns")

    print(f"Generated multi-platform icons in {out_dir}")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python scripts/build_icons.py <source_image> [output_dir]")
        raise SystemExit(1)
    src_img = Path(sys.argv[1])
    target_dir = Path(sys.argv[2]) if len(sys.argv) >= 3 else Path(__file__).resolve().parents[1] / "assets" / "icons"
    build_all_icons(src_img, target_dir)
