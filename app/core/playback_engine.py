"""High-precision monotonic clock playback engine for arbitrary FPS sequence playback."""

from __future__ import annotations

import time
from collections import deque
from typing import Optional

from PySide6.QtCore import QObject, Qt, QTimer, Signal


class PlaybackEngine(QObject):
    """Drives frame progression using wall-clock monotonic time (no integer-ms timer drift)."""

    frame_changed = Signal(int)
    playback_state_changed = Signal(bool)
    range_changed = Signal(int, int)
    fps_changed = Signal(float)
    actual_fps_updated = Signal(float)

    def __init__(self, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self._frame_count = 0
        self._current_index = 0
        self._in_index = 0
        self._out_index = 0

        self._fps: float = 24.0
        self._speed: float = 1.0
        self._play_mode: str = "loop"  # "loop" | "once" | "pingpong"
        self._reverse: bool = False
        self._loop_in_out: bool = True
        self._realtime_sync: bool = True

        self._is_playing: bool = False
        self._pingpong_dir: int = 1
        self._anchor_time: float = 0.0
        self._anchor_frame: float = 0.0

        self._frame_timestamps: deque[float] = deque(maxlen=60)
        self._last_fps_emit: float = 0.0

        self._timer = QTimer(self)
        self._timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._timer.setInterval(4)  # ~250Hz poll for crisp frame transitions up to 240fps
        self._timer.timeout.connect(self._on_tick)

    # --- Properties ---
    @property
    def frame_count(self) -> int:
        return self._frame_count

    @property
    def current_index(self) -> int:
        return self._current_index

    @property
    def in_index(self) -> int:
        return self._in_index

    @property
    def out_index(self) -> int:
        return self._out_index

    @property
    def fps(self) -> float:
        return self._fps

    @property
    def speed(self) -> float:
        return self._speed

    @property
    def effective_fps(self) -> float:
        return max(0.05, self._fps * self._speed)

    @property
    def play_mode(self) -> str:
        return self._play_mode

    @property
    def reverse(self) -> bool:
        return self._reverse

    @property
    def loop_in_out(self) -> bool:
        return self._loop_in_out

    @property
    def is_playing(self) -> bool:
        return self._is_playing

    @property
    def active_range(self) -> tuple[int, int]:
        if self._frame_count <= 0:
            return 0, 0
        if self._loop_in_out:
            return self._in_index, self._out_index
        return 0, self._frame_count - 1

    @property
    def current_direction(self) -> int:
        if self._play_mode == "pingpong":
            return self._pingpong_dir
        return -1 if self._reverse else 1

    # --- Configuration ---
    def set_frame_count(self, count: int, reset_range: bool = True) -> None:
        self.pause()
        self._frame_count = max(0, count)
        if reset_range:
            self._in_index = 0
            self._out_index = max(0, self._frame_count - 1)
        else:
            self._in_index = min(self._in_index, max(0, self._frame_count - 1))
            self._out_index = min(max(self._in_index, self._out_index), max(0, self._frame_count - 1))
        self._current_index = self._in_index if self._frame_count > 0 else 0
        self.range_changed.emit(self._in_index, self._out_index)
        self.frame_changed.emit(self._current_index)

    def set_fps(self, fps: float) -> None:
        clamped = max(0.5, min(240.0, float(fps)))
        if abs(clamped - self._fps) < 1e-6:
            return
        self._fps = clamped
        self._reset_clock_anchor()
        self.fps_changed.emit(self._fps)

    def set_speed(self, speed: float) -> None:
        self._speed = max(0.1, min(8.0, float(speed)))
        self._reset_clock_anchor()

    def set_play_mode(self, mode: str) -> None:
        if mode in ("loop", "once", "pingpong"):
            self._play_mode = mode
            self._pingpong_dir = -1 if self._reverse else 1
            self._reset_clock_anchor()

    def set_reverse(self, reverse: bool) -> None:
        self._reverse = bool(reverse)
        self._pingpong_dir = -1 if self._reverse else 1
        self._reset_clock_anchor()

    def set_loop_in_out(self, enabled: bool) -> None:
        self._loop_in_out = bool(enabled)
        self._reset_clock_anchor()

    def set_realtime_sync(self, enabled: bool) -> None:
        self._realtime_sync = bool(enabled)
        self._reset_clock_anchor()

    def set_range(self, in_index: int, out_index: int) -> None:
        if self._frame_count <= 0:
            return
        new_in = max(0, min(in_index, self._frame_count - 1))
        new_out = max(new_in, min(out_index, self._frame_count - 1))
        if new_in == self._in_index and new_out == self._out_index:
            return
        self._in_index = new_in
        self._out_index = new_out
        self.range_changed.emit(self._in_index, self._out_index)
        if self._loop_in_out and not (self._in_index <= self._current_index <= self._out_index):
            self.seek(self._in_index)

    def set_in_point_to_current(self) -> None:
        if self._frame_count <= 0:
            return
        out_idx = max(self._current_index, self._out_index)
        self.set_range(self._current_index, out_idx)

    def set_out_point_to_current(self) -> None:
        if self._frame_count <= 0:
            return
        in_idx = min(self._in_index, self._current_index)
        self.set_range(in_idx, self._current_index)

    def reset_range(self) -> None:
        if self._frame_count <= 0:
            return
        self.set_range(0, self._frame_count - 1)

    # --- Transport Controls ---
    def play(self) -> None:
        if self._frame_count <= 1 or self._is_playing:
            return
        r_start, r_end = self.active_range
        if self._play_mode == "once":
            if not self._reverse and self._current_index >= r_end:
                self._current_index = r_start
                self.frame_changed.emit(self._current_index)
            elif self._reverse and self._current_index <= r_start:
                self._current_index = r_end
                self.frame_changed.emit(self._current_index)
        elif not (r_start <= self._current_index <= r_end):
            self._current_index = r_end if self._reverse else r_start
            self.frame_changed.emit(self._current_index)

        self._is_playing = True
        self._pingpong_dir = -1 if self._reverse else 1
        self._frame_timestamps.clear()
        self._reset_clock_anchor()
        self._timer.start()
        self.playback_state_changed.emit(True)

    def pause(self) -> None:
        if not self._is_playing:
            return
        self._is_playing = False
        self._timer.stop()
        self.actual_fps_updated.emit(0.0)
        self.playback_state_changed.emit(False)

    def toggle_play(self) -> None:
        if self._is_playing:
            self.pause()
        else:
            self.play()

    def seek(self, index: int) -> None:
        if self._frame_count <= 0:
            return
        clamped = max(0, min(index, self._frame_count - 1))
        self._current_index = clamped
        self._reset_clock_anchor()
        self.frame_changed.emit(self._current_index)

    def step(self, delta: int) -> None:
        if self._frame_count <= 0:
            return
        self.pause()
        r_start, r_end = self.active_range
        span = r_end - r_start + 1
        if span <= 1:
            return
        if self._loop_in_out and r_start <= self._current_index <= r_end:
            new_idx = r_start + ((self._current_index - r_start + delta) % span)
        else:
            new_idx = max(0, min(self._frame_count - 1, self._current_index + delta))
        self.seek(new_idx)

    # --- Internal Clock ---
    def _reset_clock_anchor(self) -> None:
        self._anchor_time = time.perf_counter()
        self._anchor_frame = float(self._current_index)

    def _on_tick(self) -> None:
        if not self._is_playing or self._frame_count <= 1:
            return

        r_start, r_end = self.active_range
        span = r_end - r_start + 1
        if span <= 1:
            self.pause()
            return

        now = time.perf_counter()
        elapsed = now - self._anchor_time
        delta_frames_float = elapsed * self.effective_fps
        steps = int(delta_frames_float)
        if steps <= 0:
            return

        # In frame-accurate mode, advance at most 1 frame per tick
        if not self._realtime_sync and steps > 1:
            steps = 1
            self._anchor_time = now
            self._anchor_frame = float(self._current_index)
        else:
            # Advance anchor smoothly without losing sub-frame fractional remainder
            consumed_sec = steps / self.effective_fps
            self._anchor_time += consumed_sec

        next_idx = self._advance_index(self._current_index, steps, r_start, r_end)
        if next_idx is None:
            # Reached end in "once" mode
            self._current_index = r_start if self._reverse else r_end
            self.frame_changed.emit(self._current_index)
            self.pause()
            return

        if next_idx != self._current_index:
            self._current_index = next_idx
            self.frame_changed.emit(self._current_index)
            self._record_fps(now)

    def _advance_index(self, current: int, steps: int, r_start: int, r_end: int) -> Optional[int]:
        span = r_end - r_start + 1
        if self._play_mode == "loop":
            direction = -1 if self._reverse else 1
            return r_start + ((current - r_start + steps * direction) % span)

        if self._play_mode == "once":
            direction = -1 if self._reverse else 1
            candidate = current + steps * direction
            if candidate > r_end or candidate < r_start:
                return None
            return candidate

        # Ping-pong mode
        pos = current
        for _ in range(steps):
            pos += self._pingpong_dir
            if pos >= r_end:
                pos = r_end
                self._pingpong_dir = -1
            elif pos <= r_start:
                pos = r_start
                self._pingpong_dir = 1
        return pos

    def _record_fps(self, now: float) -> None:
        self._frame_timestamps.append(now)
        if now - self._last_fps_emit >= 0.25 and len(self._frame_timestamps) >= 2:
            dt = self._frame_timestamps[-1] - self._frame_timestamps[0]
            if dt > 0:
                actual = (len(self._frame_timestamps) - 1) / dt
                self.actual_fps_updated.emit(actual)
            self._last_fps_emit = now
