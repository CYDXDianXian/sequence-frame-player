"""Application entry point for Sequence Frame Player."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from app.ui.main_window import MainWindow
from app.ui.theme import DARK_STUDIO_QSS


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="序列帧播放器 (Sequence Frame Player)")
    parser.add_argument(
        "paths",
        nargs="*",
        help="可选：启动时直接打开的单帧图片、序列目录或音频文件路径",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)

    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )
    app = QApplication(sys.argv)
    app.setApplicationName("Sequence Frame Player")
    app.setOrganizationName("Antigravity")
    app.setStyleSheet(DARK_STUDIO_QSS)

    initial_paths = [Path(p) for p in args.paths if Path(p).exists()]
    window = MainWindow(initial_paths=initial_paths or None)
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
