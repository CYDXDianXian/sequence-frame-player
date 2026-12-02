"""Application entry point for Sequence Frame Player."""

from __future__ import annotations

import argparse
import ctypes
import os
import platform
import sys
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

from app.ui.main_window import MainWindow
from app.ui.theme import DARK_STUDIO_QSS
from app.utils.paths import find_ffmpeg, get_app_icon_path, is_frozen


def _configure_stdio_utf8() -> None:
    """Ensure stdout/stderr can output UTF-8 characters (e.g. on cp1252 Windows runners/consoles)."""
    for stream_name in ("stdout", "stderr"):
        stream = getattr(sys, stream_name, None)
        if stream is not None and hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="序列帧播放器 (Sequence Frame Player)")
    parser.add_argument(
        "paths",
        nargs="*",
        help="可选：启动时直接打开的单帧图片、序列目录或音频文件路径",
    )
    parser.add_argument(
        "--self-check",
        action="store_true",
        help="运行无头启动自检（用于 CI 打包验证）并退出",
    )
    return parser.parse_args(argv)


def _configure_platform_app_id() -> None:
    """Bind Windows taskbar grouping & custom icon to a dedicated AppUserModelID."""
    if platform.system() == "Windows":
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(  # type: ignore[attr-defined]
                "Antigravity.SequenceFramePlayer.1"
            )
        except Exception:
            pass


def _apply_app_icon(app: QApplication) -> Path | None:
    icon_path = get_app_icon_path()
    if icon_path is not None:
        app.setWindowIcon(QIcon(str(icon_path)))
    return icon_path


def _run_self_check() -> int:
    """Verify Qt GUI, core modules, icon assets, and bundled FFmpeg in offscreen mode."""
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    app.setApplicationName("Sequence Frame Player")
    app.setOrganizationName("Antigravity")
    app.setStyleSheet(DARK_STUDIO_QSS)
    icon_path = _apply_app_icon(app)

    window = MainWindow(initial_paths=None)
    app.processEvents()

    ffmpeg_path = find_ffmpeg()
    print("[self-check] MainWindow initialized OK")
    print(f"[self-check] Icon: {icon_path or 'not found'}")
    print(f"[self-check] FFmpeg: {ffmpeg_path or 'not found'}")

    window.close()
    app.processEvents()

    if is_frozen() and not ffmpeg_path:
        print("[self-check] ERROR: Bundled FFmpeg not found in frozen package!", file=sys.stderr)
        return 1
    return 0


def main(argv: list[str] | None = None) -> int:
    _configure_stdio_utf8()
    _configure_platform_app_id()
    args = parse_args(sys.argv[1:] if argv is None else argv)

    if args.self_check:
        return _run_self_check()

    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )
    app = QApplication(sys.argv)
    app.setApplicationName("Sequence Frame Player")
    app.setOrganizationName("Antigravity")
    app.setStyleSheet(DARK_STUDIO_QSS)
    _apply_app_icon(app)

    initial_paths = [Path(p) for p in args.paths if Path(p).exists()]
    window = MainWindow(initial_paths=initial_paths or None)
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
