"""Thread-safe LRU QImage frame cache with background QThreadPool preloading."""

from __future__ import annotations

import os
import threading
from collections import OrderedDict
from pathlib import Path
from typing import Optional

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal
from PySide6.QtGui import QImage, QImageReader

from app.core.models import FrameItem


class _FrameLoadSignals(QObject):
    loaded = Signal(int, int, Path, QImage)  # generation, frame_index, path, image


class _FrameLoadTask(QRunnable):
    def __init__(self, generation: int, frame_index: int, path: Path, signals: _FrameLoadSignals) -> None:
        super().__init__()
        self.setAutoDelete(True)
        self._generation = generation
        self._frame_index = frame_index
        self._path = path
        self._signals = signals

    def run(self) -> None:
        reader = QImageReader(str(self._path))
        reader.setAutoTransform(True)
        image = reader.read()
        self._signals.loaded.emit(self._generation, self._frame_index, self._path, image)


class FrameCache(QObject):
    """Asynchronous lookahead frame cache capped by memory budget."""

    frame_ready = Signal(int)  # frame_index ready in cache
    cache_updated = Signal()  # cached index set or memory usage changed

    def __init__(self, max_memory_mb: int = 1536, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self._max_bytes = max(128, max_memory_mb) * 1024 * 1024
        self._lock = threading.Lock()
        self._cache: OrderedDict[Path, QImage] = OrderedDict()
        self._current_bytes = 0
        self._in_flight: set[Path] = set()
        self._frames: list[FrameItem] = []
        self._path_to_indices: dict[Path, list[int]] = {}
        self._generation = 0

        self._pool = QThreadPool(self)
        self._pool.setMaxThreadCount(min(6, max(2, (os.cpu_count() or 4) // 2)))

        self._signals = _FrameLoadSignals()
        self._signals.loaded.connect(self._on_frame_loaded)

    def set_frames(self, frames: list[FrameItem]) -> None:
        with self._lock:
            self._generation += 1
            self._frames = list(frames)
            self._cache.clear()
            self._current_bytes = 0
            self._in_flight.clear()
            self._path_to_indices.clear()
            for idx, item in enumerate(self._frames):
                self._path_to_indices.setdefault(item.path, []).append(idx)
        self.cache_updated.emit()

    def clear(self) -> None:
        self.set_frames([])

    def get_frame(self, index: int, sync_fallback: bool = False) -> Optional[QImage]:
        """Return cached QImage for frame index. Optionally decode synchronously if missing."""
        if not (0 <= index < len(self._frames)):
            return None
        path = self._frames[index].path
        with self._lock:
            img = self._cache.get(path)
            if img is not None:
                self._cache.move_to_end(path)
                return img

        if sync_fallback:
            reader = QImageReader(str(path))
            reader.setAutoTransform(True)
            img = reader.read()
            if not img.isNull():
                self._store_image(path, img)
                self.cache_updated.emit()
                return img
            return None

        self._schedule_load(index, path)
        return None

    def prefetch_around(
        self,
        center_index: int,
        direction: int = 1,
        ahead: int = 24,
        behind: int = 4,
        range_start: int = 0,
        range_end: Optional[int] = None,
    ) -> None:
        """Queue asynchronous decode tasks around current playhead."""
        total = len(self._frames)
        if total == 0:
            return
        r_start = max(0, min(range_start, total - 1))
        r_end = total - 1 if range_end is None else max(r_start, min(range_end, total - 1))
        span = r_end - r_start + 1
        if span <= 0:
            return

        order: list[int] = [center_index]
        step = 1 if direction >= 0 else -1
        for offset in range(1, min(ahead + 1, span)):
            idx = r_start + ((center_index - r_start + offset * step) % span)
            order.append(idx)
        for offset in range(1, min(behind + 1, span)):
            idx = r_start + ((center_index - r_start - offset * step) % span)
            order.append(idx)

        seen_paths: set[Path] = set()
        for idx in order:
            if not (0 <= idx < total):
                continue
            path = self._frames[idx].path
            if path in seen_paths:
                continue
            seen_paths.add(path)
            self._schedule_load(idx, path)

    def _schedule_load(self, index: int, path: Path) -> None:
        with self._lock:
            if path in self._cache or path in self._in_flight:
                return
            self._in_flight.add(path)
            gen = self._generation

        task = _FrameLoadTask(gen, index, path, self._signals)
        self._pool.start(task)

    def _store_image(self, path: Path, image: QImage) -> None:
        img_bytes = image.sizeInBytes()
        with self._lock:
            if path in self._cache:
                old = self._cache.pop(path)
                self._current_bytes -= old.sizeInBytes()
            self._cache[path] = image
            self._current_bytes += img_bytes

            while self._current_bytes > self._max_bytes and len(self._cache) > 4:
                _old_path, old_img = self._cache.popitem(last=False)
                self._current_bytes -= old_img.sizeInBytes()

    def _on_frame_loaded(self, generation: int, frame_index: int, path: Path, image: QImage) -> None:
        with self._lock:
            if generation != self._generation:
                return
            self._in_flight.discard(path)

        if not image.isNull():
            self._store_image(path, image)
            indices = self._path_to_indices.get(path, [frame_index])
            for idx in indices:
                self.frame_ready.emit(idx)
            self.cache_updated.emit()

    def cached_indices(self) -> set[int]:
        with self._lock:
            cached_paths = set(self._cache.keys())
            result: set[int] = set()
            for path in cached_paths:
                for idx in self._path_to_indices.get(path, ()):
                    result.add(idx)
            return result

    def memory_usage_mb(self) -> float:
        with self._lock:
            return self._current_bytes / (1024 * 1024)
