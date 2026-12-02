"""Custom NLE-style timeline with playhead scrubbing, In/Out range handles, cache bar, and audio waveform."""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QMouseEvent, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QWidget

from app.core.models import AudioTrackInfo


class RangeTimeline(QWidget):
    """Interactive frame timeline with draggable In/Out handles and audio waveform overlay."""

    scrub_requested = Signal(int)  # user dragged playhead to frame index
    range_edited = Signal(int, int)  # user dragged In or Out handle

    HANDLE_HIT_PX = 12
    MARGIN_X = 16

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setMinimumHeight(88)
        self.setMaximumHeight(96)
        self.setMouseTracking(True)

        self._frame_count: int = 0
        self._current_index: int = 0
        self._in_index: int = 0
        self._out_index: int = 0
        self._cached_indices: set[int] = set()
        self._placeholder_indices: set[int] = set()

        self._fps: float = 24.0
        self._audio_track: Optional[AudioTrackInfo] = None
        self._audio_sync_mode: str = "fit_range"
        self._audio_offset_sec: float = 0.0

        self._drag_target: Optional[str] = None  # "playhead" | "in" | "out"

    # --- State Setters ---
    def set_sequence_state(
        self,
        frame_count: int,
        in_index: int,
        out_index: int,
        current_index: int,
        placeholder_indices: Optional[set[int]] = None,
    ) -> None:
        self._frame_count = max(0, frame_count)
        self._in_index = max(0, min(in_index, max(0, self._frame_count - 1)))
        self._out_index = max(self._in_index, min(out_index, max(0, self._frame_count - 1)))
        self._current_index = max(0, min(current_index, max(0, self._frame_count - 1)))
        if placeholder_indices is not None:
            self._placeholder_indices = set(placeholder_indices)
        self.update()

    def set_current_index(self, index: int) -> None:
        if self._frame_count <= 0:
            return
        clamped = max(0, min(index, self._frame_count - 1))
        if clamped != self._current_index:
            self._current_index = clamped
            self.update()

    def set_range(self, in_index: int, out_index: int) -> None:
        if self._frame_count <= 0:
            return
        self._in_index = max(0, min(in_index, self._frame_count - 1))
        self._out_index = max(self._in_index, min(out_index, self._frame_count - 1))
        self.update()

    def set_cached_indices(self, indices: set[int]) -> None:
        self._cached_indices = indices
        self.update()

    def set_audio_display(
        self,
        track: Optional[AudioTrackInfo],
        fps: float,
        sync_mode: str,
        offset_sec: float,
    ) -> None:
        self._audio_track = track
        self._fps = max(0.5, fps)
        self._audio_sync_mode = sync_mode
        self._audio_offset_sec = offset_sec
        self.update()

    # --- Coordinate Helpers ---
    def _track_rect(self) -> QRectF:
        return QRectF(self.MARGIN_X, 24.0, max(10.0, self.width() - self.MARGIN_X * 2), self.height() - 36.0)

    def _index_to_x(self, index: int) -> float:
        rect = self._track_rect()
        if self._frame_count <= 1:
            return rect.left()
        frac = max(0.0, min(1.0, index / (self._frame_count - 1)))
        return rect.left() + frac * rect.width()

    def _x_to_index(self, x: float) -> int:
        rect = self._track_rect()
        if self._frame_count <= 1 or rect.width() <= 0:
            return 0
        frac = max(0.0, min(1.0, (x - rect.left()) / rect.width()))
        return int(round(frac * (self._frame_count - 1)))

    # --- Mouse Interaction ---
    def mousePressEvent(self, event: QMouseEvent) -> None:
        if self._frame_count <= 0 or event.button() != Qt.MouseButton.LeftButton:
            return
        x = event.position().x()
        in_x = self._index_to_x(self._in_index)
        out_x = self._index_to_x(self._out_index)

        # Check handle proximity first (if handles overlap, prefer the side mouse is on)
        dist_in = abs(x - in_x)
        dist_out = abs(x - out_x)
        if dist_in <= self.HANDLE_HIT_PX and dist_out <= self.HANDLE_HIT_PX:
            self._drag_target = "in" if x < in_x else "out"
        elif dist_in <= self.HANDLE_HIT_PX:
            self._drag_target = "in"
        elif dist_out <= self.HANDLE_HIT_PX:
            self._drag_target = "out"
        else:
            self._drag_target = "playhead"
            idx = self._x_to_index(x)
            self._current_index = idx
            self.scrub_requested.emit(idx)
            self.update()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._frame_count <= 0:
            return
        x = event.position().x()

        if self._drag_target is None:
            in_x = self._index_to_x(self._in_index)
            out_x = self._index_to_x(self._out_index)
            if abs(x - in_x) <= self.HANDLE_HIT_PX or abs(x - out_x) <= self.HANDLE_HIT_PX:
                self.setCursor(Qt.CursorShape.SizeHorCursor)
            else:
                self.setCursor(Qt.CursorShape.PointingHandCursor)
            return

        idx = self._x_to_index(x)
        if self._drag_target == "playhead":
            if idx != self._current_index:
                self._current_index = idx
                self.scrub_requested.emit(idx)
                self.update()
        elif self._drag_target == "in":
            new_in = min(idx, self._out_index)
            if new_in != self._in_index:
                self._in_index = new_in
                self.range_edited.emit(self._in_index, self._out_index)
                self.update()
        elif self._drag_target == "out":
            new_out = max(idx, self._in_index)
            if new_out != self._out_index:
                self._out_index = new_out
                self.range_edited.emit(self._in_index, self._out_index)
                self.update()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        self._drag_target = None

    # --- Painting ---
    def paintEvent(self, event) -> None:  # type: ignore[override]
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.fillRect(self.rect(), QColor("#15181F"))

        track = self._track_rect()
        p.setBrush(QColor("#1D222D"))
        p.setPen(QPen(QColor("#2B3242"), 1))
        p.drawRoundedRect(track, 5, 5)

        if self._frame_count <= 0:
            p.setPen(QColor("#6B7280"))
            p.drawText(track, Qt.AlignmentFlag.AlignCenter, "导入序列帧后可在此拖拽时间轴与设置导出入出点 [In / Out]")
            p.end()
            return

        # 1. Ruler ticks & frame labels
        self._paint_ruler(p, track)

        # 2. Audio waveform overlay
        if self._audio_track and self._audio_track.peaks and self._audio_track.duration_sec > 0:
            self._paint_waveform(p, track)

        # 3. Placeholder (missing-frame fill) markers
        if self._placeholder_indices:
            p.setPen(QPen(QColor(239, 68, 68, 170), 2))
            for idx in self._placeholder_indices:
                x = self._index_to_x(idx)
                p.drawLine(QPointF(x, track.top() + 2), QPointF(x, track.top() + 9))

        # 4. Selected In..Out range highlight & outside dim mask
        in_x = self._index_to_x(self._in_index)
        out_x = self._index_to_x(self._out_index)

        if in_x > track.left():
            p.fillRect(QRectF(track.left(), track.top(), in_x - track.left(), track.height()), QColor(8, 10, 14, 155))
        if out_x < track.right():
            p.fillRect(QRectF(out_x, track.top(), track.right() - out_x, track.height()), QColor(8, 10, 14, 155))

        range_rect = QRectF(in_x, track.top(), max(2.0, out_x - in_x), track.height())
        p.fillRect(range_rect, QColor(59, 130, 246, 26))
        p.setPen(QPen(QColor("#F59E0B"), 1.5))
        p.drawLine(QPointF(in_x, track.top()), QPointF(out_x, track.top()))
        p.drawLine(QPointF(in_x, track.bottom()), QPointF(out_x, track.bottom()))

        # 5. Cache bar along bottom of track
        self._paint_cache_bar(p, track)

        # 6. In / Out drag handles
        self._paint_range_handle(p, in_x, track, is_in=True)
        self._paint_range_handle(p, out_x, track, is_in=False)

        # 7. Playhead needle
        cur_x = self._index_to_x(self._current_index)
        p.setPen(QPen(QColor("#38BDF8"), 2))
        p.drawLine(QPointF(cur_x, track.top() - 6), QPointF(cur_x, track.bottom() + 4))
        head = QPolygonF(
            [
                QPointF(cur_x - 6, track.top() - 10),
                QPointF(cur_x + 6, track.top() - 10),
                QPointF(cur_x, track.top() - 2),
            ]
        )
        p.setBrush(QColor("#38BDF8"))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawPolygon(head)

        p.end()

    def _paint_ruler(self, p: QPainter, track: QRectF) -> None:
        font = QFont("SF Mono", 10)
        p.setFont(font)
        max_ticks = max(2, int(track.width() // 65))
        step = max(1, (self._frame_count - 1) // max_ticks) if self._frame_count > 1 else 1

        p.setPen(QColor("#6B7280"))
        tick_indices = list(range(0, self._frame_count, step))
        if self._frame_count - 1 not in tick_indices:
            tick_indices.append(self._frame_count - 1)

        for idx in tick_indices:
            x = self._index_to_x(idx)
            p.drawLine(QPointF(x, track.top() - 5), QPointF(x, track.top()))
            label = str(idx + 1)
            p.drawText(QRectF(x - 22, 4, 44, 15), Qt.AlignmentFlag.AlignCenter, label)

    def _paint_waveform(self, p: QPainter, track: QRectF) -> None:
        assert self._audio_track is not None
        peaks = self._audio_track.peaks
        audio_dur = self._audio_track.duration_sec
        if not peaks or audio_dur <= 0 or self._fps <= 0:
            return

        total_seq_sec = max(1, self._frame_count) / self._fps
        if self._audio_sync_mode == "fit_range":
            origin_sec = (self._in_index / self._fps) - self._audio_offset_sec
        else:
            origin_sec = -self._audio_offset_sec

        p.save()
        p.setClipRect(track.adjusted(1, 2, -1, -6))
        mid_y = track.top() + (track.height() - 6) * 0.5
        max_half_h = (track.height() - 12) * 0.46
        pen = QPen(QColor(56, 189, 248, 125), 1.2)
        p.setPen(pen)

        num_peaks = len(peaks)
        step_px = max(1.0, track.width() / 420.0)
        x = track.left()
        while x <= track.right():
            frac = (x - track.left()) / max(1.0, track.width())
            t_sec = frac * total_seq_sec
            audio_t = t_sec - origin_sec
            if 0.0 <= audio_t <= audio_dur:
                bin_idx = min(num_peaks - 1, int((audio_t / audio_dur) * num_peaks))
                amp = peaks[bin_idx] * max_half_h
                p.drawLine(QPointF(x, mid_y - amp), QPointF(x, mid_y + amp))
            x += step_px
        p.restore()

    def _paint_cache_bar(self, p: QPainter, track: QRectF) -> None:
        if not self._cached_indices or self._frame_count <= 0:
            return
        bar_y = track.bottom() - 4.5
        bar_h = 3.5
        seg_w = max(2.0, track.width() / max(1, self._frame_count))
        p.setBrush(QColor("#10B981"))
        p.setPen(Qt.PenStyle.NoPen)
        for idx in self._cached_indices:
            if 0 <= idx < self._frame_count:
                x = self._index_to_x(idx)
                p.drawRect(QRectF(x - seg_w * 0.5, bar_y, seg_w, bar_h))

    def _paint_range_handle(self, p: QPainter, x: float, track: QRectF, is_in: bool) -> None:
        color = QColor("#F59E0B")
        p.setPen(QPen(color, 2.5))
        p.drawLine(QPointF(x, track.top()), QPointF(x, track.bottom()))

        # Bracket tab
        tab_w = 8.0
        tab_h = 12.0
        tab_x = x if is_in else (x - tab_w)
        tab_rect = QRectF(tab_x, track.top() + 2, tab_w, tab_h)
        p.setBrush(color)
        p.setPen(Qt.PenStyle.NoPen)
        p.drawRoundedRect(tab_rect, 2, 2)
