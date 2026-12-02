"""Smart image sequence detection from a single frame file or directory."""

from __future__ import annotations

import re
from collections import Counter
from pathlib import Path
from typing import Optional

from app.core.models import (
    SUPPORTED_AUDIO_EXTS,
    SUPPORTED_IMAGE_EXTS,
    FrameItem,
    SequenceInfo,
)

DIGIT_SPAN_RE = re.compile(r"\d+")
MAX_MISSING_GAP_SCAN = 100_000


def is_supported_image(path: Path) -> bool:
    return path.is_file() and path.suffix.lower() in SUPPORTED_IMAGE_EXTS


def is_supported_audio(path: Path) -> bool:
    return path.is_file() and path.suffix.lower() in SUPPORTED_AUDIO_EXTS


def _probe_image_meta(path: Path) -> tuple[int, int, bool]:
    """Read width, height, and alpha flag using Qt's QImageReader (fast, no full decode if possible)."""
    try:
        from PySide6.QtGui import QImage, QImageReader

        reader = QImageReader(str(path))
        size = reader.size()
        img_format = reader.imageFormat()
        width = size.width() if size.isValid() else 0
        height = size.height() if size.isValid() else 0
        has_alpha = False
        if img_format != QImage.Format.Format_Invalid:
            has_alpha = QImage.toPixelFormat(img_format).alphaUsage() == QImage.toPixelFormat(
                QImage.Format.Format_ARGB32
            ).alphaUsage()
        else:
            img = reader.read()
            if not img.isNull():
                width, height = img.width(), img.height()
                has_alpha = img.hasAlphaChannel()
        return width, height, has_alpha
    except Exception:
        return 0, 0, False


def _match_pattern_in_files(
    candidates: list[Path],
    prefix: str,
    suffix: str,
    ext_lower: str,
) -> list[tuple[int, str, Path]]:
    """Find all candidate files matching exact prefix + digits + suffix + extension."""
    matched: list[tuple[int, str, Path]] = []
    prefix_len = len(prefix)
    suffix_len = len(suffix)
    for path in candidates:
        if path.suffix.lower() != ext_lower:
            continue
        stem = path.stem
        if not stem.startswith(prefix):
            continue
        if suffix_len and not stem.endswith(suffix):
            continue
        mid_end = len(stem) - suffix_len if suffix_len else len(stem)
        if mid_end <= prefix_len:
            continue
        mid = stem[prefix_len:mid_end]
        if mid.isdigit():
            matched.append((int(mid), mid, path))
    matched.sort(key=lambda item: (item[0], len(item[1]), item[2].name))
    return matched


def _build_sequence_info(
    directory: Path,
    prefix: str,
    suffix: str,
    extension: str,
    matched: list[tuple[int, str, Path]],
) -> SequenceInfo:
    frames = [
        FrameItem(path=path, frame_number=frame_num, index=idx)
        for idx, (frame_num, _digits, path) in enumerate(matched)
    ]

    # Determine zero-padding width
    padded_lengths = [len(digits) for _num, digits, _p in matched if len(digits) > 1 and digits.startswith("0")]
    if padded_lengths:
        padding = Counter(padded_lengths).most_common(1)[0][0]
    else:
        lengths = {len(digits) for _num, digits, _p in matched}
        padding = next(iter(lengths)) if len(lengths) == 1 and len(matched) > 1 else 0

    hash_token = "#" * padding if padding > 0 else "#"
    pattern_name = f"{prefix}{hash_token}{suffix}{extension}" if matched else f"{prefix}{suffix}{extension}"

    # Detect missing frame gaps safely
    missing: list[int] = []
    if len(frames) >= 2:
        nums = sorted({f.frame_number for f in frames})
        span = nums[-1] - nums[0]
        if span <= MAX_MISSING_GAP_SCAN:
            present = set(nums)
            missing = [n for n in range(nums[0], nums[-1] + 1) if n not in present]

    width, height, has_alpha = _probe_image_meta(frames[0].path) if frames else (0, 0, False)

    return SequenceInfo(
        directory=directory,
        pattern_name=pattern_name,
        prefix=prefix,
        suffix=suffix,
        extension=extension,
        padding=padding,
        frames=frames,
        missing_frames=missing,
        width=width,
        height=height,
        has_alpha=has_alpha,
    )


def _detect_single_sequence_for_seed(seed_file: Path, dir_images: list[Path]) -> SequenceInfo:
    """Resolve the sequence containing seed_file by disambiguating digit groups right-to-left."""
    stem = seed_file.stem
    ext = seed_file.suffix
    ext_lower = ext.lower()
    spans = list(DIGIT_SPAN_RE.finditer(stem))

    if not spans:
        width, height, has_alpha = _probe_image_meta(seed_file)
        return SequenceInfo(
            directory=seed_file.parent,
            pattern_name=seed_file.name,
            prefix=stem,
            suffix="",
            extension=ext,
            padding=0,
            frames=[FrameItem(path=seed_file, frame_number=0, index=0)],
            missing_frames=[],
            width=width,
            height=height,
            has_alpha=has_alpha,
        )

    best_tuple: Optional[tuple[str, str, list[tuple[int, str, Path]]]] = None

    # Scan digit groups from rightmost to leftmost; first group matching >= 2 files wins.
    for span in reversed(spans):
        prefix = stem[: span.start()]
        suffix = stem[span.end() :]
        matched = _match_pattern_in_files(dir_images, prefix, suffix, ext_lower)
        if len(matched) >= 2:
            best_tuple = (prefix, suffix, matched)
            break
        if best_tuple is None:
            best_tuple = (prefix, suffix, matched)

    assert best_tuple is not None
    prefix, suffix, matched = best_tuple
    return _build_sequence_info(seed_file.parent, prefix, suffix, ext, matched)


def detect_sequences_in_directory(directory: Path) -> list[SequenceInfo]:
    """Scan a directory and group all supported image files into distinct sequences."""
    if not directory.is_dir():
        return []

    dir_images = sorted(
        (p for p in directory.iterdir() if is_supported_image(p)),
        key=lambda p: p.name.lower(),
    )
    if not dir_images:
        return []

    visited: set[Path] = set()
    sequences: list[SequenceInfo] = []

    for img_path in dir_images:
        if img_path in visited:
            continue
        seq = _detect_single_sequence_for_seed(img_path, dir_images)
        for frame in seq.frames:
            visited.add(frame.path)
        sequences.append(seq)

    # Sort primarily by frame count descending, then pattern name ascending
    sequences.sort(key=lambda s: (-s.frame_count, s.pattern_name.lower()))
    return sequences


def detect_sequences_from_file(seed_file: Path) -> tuple[SequenceInfo, list[SequenceInfo]]:
    """Given a single frame file, return (its_sequence, all_sequences_in_same_directory)."""
    seed_file = seed_file.resolve()
    directory = seed_file.parent
    all_seqs = detect_sequences_in_directory(directory)

    for seq in all_seqs:
        if any(f.path.resolve() == seed_file for f in seq.frames):
            return seq, all_seqs

    # Fallback if somehow not found
    dir_images = [p for p in directory.iterdir() if is_supported_image(p)]
    seq = _detect_single_sequence_for_seed(seed_file, dir_images)
    return seq, [seq] + [s for s in all_seqs if s.pattern_name != seq.pattern_name]


def detect_from_dropped_paths(
    paths: list[Path],
) -> tuple[Optional[SequenceInfo], list[SequenceInfo], Optional[Path]]:
    """
    Classify dropped files/folders into (selected_sequence, all_sequences, audio_path).
    Supports dropping:
      - a single image frame -> auto-detects its whole sequence
      - a directory -> scans all sequences inside
      - an audio file (alone or alongside frames) -> attaches audio
      - multiple selected images -> detects sequence from the first image
    """
    selected_seq: Optional[SequenceInfo] = None
    all_seqs: list[SequenceInfo] = []
    audio_path: Optional[Path] = None

    image_paths: list[Path] = []
    dir_paths: list[Path] = []

    for raw in paths:
        p = raw.resolve()
        if p.is_dir():
            dir_paths.append(p)
        elif is_supported_audio(p) and audio_path is None:
            audio_path = p
        elif is_supported_image(p):
            image_paths.append(p)

    if image_paths:
        selected_seq, all_seqs = detect_sequences_from_file(image_paths[0])
    elif dir_paths:
        all_seqs = detect_sequences_in_directory(dir_paths[0])
        if all_seqs:
            selected_seq = all_seqs[0]

    return selected_seq, all_seqs, audio_path
