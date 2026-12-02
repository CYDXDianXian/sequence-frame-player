"""Cross-platform path and external binary resolution (dev & frozen modes)."""

from __future__ import annotations

import os
import platform
import shutil
import sys
from pathlib import Path
from typing import Optional


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def get_resource_dir() -> Path:
    if is_frozen() and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS)
    return Path(__file__).resolve().parents[2]


def find_external_binary(name: str) -> Optional[str]:
    """Locate ffmpeg/ffprobe across bundled, adjacent, PATH, and Homebrew locations."""
    exe_name = f"{name}.exe" if platform.system() == "Windows" else name
    candidates: list[Path] = []

    # 1. Bundled bin/ inside resource_dir
    candidates.append(get_resource_dir() / "bin" / exe_name)

    # 2. Adjacent bin/ next to executable (and next to .app bundle on macOS)
    exe_dir = Path(sys.executable).resolve().parent
    candidates.append(exe_dir / "bin" / exe_name)
    if platform.system() == "Darwin":
        candidates.append(exe_dir.parent.parent.parent / "bin" / exe_name)

    for candidate in candidates:
        if candidate.is_file() and os.access(candidate, os.X_OK):
            return str(candidate)

    # 3. System PATH
    found = shutil.which(name)
    if found:
        return found

    # 4. macOS Homebrew explicit fallbacks (Finder double-click does not load .zshrc)
    if platform.system() == "Darwin":
        for brew_dir in ("/opt/homebrew/bin", "/usr/local/bin"):
            candidate = Path(brew_dir) / exe_name
            if candidate.is_file() and os.access(candidate, os.X_OK):
                return str(candidate)

    return None


def find_ffmpeg() -> Optional[str]:
    return find_external_binary("ffmpeg")


def find_ffprobe() -> Optional[str]:
    return find_external_binary("ffprobe")


def get_app_icon_path() -> Optional[Path]:
    """Return the best platform-appropriate application icon path."""
    icon_dir = get_resource_dir() / "assets" / "icons"
    system = platform.system()
    if system == "Darwin":
        candidates = ["app_icon_macos.png", "app_icon.icns", "app_icon.png"]
    elif system == "Windows":
        candidates = ["app_icon.ico", "app_icon.png", "app_icon_256.png"]
    else:
        candidates = ["app_icon.png", "app_icon_512.png", "app_icon_256.png"]

    for name in candidates:
        candidate = icon_dir / name
        if candidate.is_file():
            return candidate
    return None

