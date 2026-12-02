"""Interactive sequence frame canvas with drag-drop, zoom/pan, onion skin, and channel inspection."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from PySide6.QtCore import QPoint, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QDragEnterEvent,
    QDragLeaveEvent,
    QDropEvent,
    QFont,
    QImage,
    QMouseEvent,
    QPainter,
    QPen,
    QPixmap,
    QWheelEvent,
)
from PySide6.QtWidgets import QWidget


class CanvasView(QWidget):
    """High-performance frame preview canvas supporting animator inspection tools."""

    files_dropped = Signal(list)  # list[Path]
    zoom_changed = Signal(float)
    open_file_requested = Signal()
    open_folder_requested = Signal()

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setAcceptDrops(True)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMinimumSize(400, 300)

        self._image: Optional[QImage] = None
        self._onion_prev: list[QImage] = []
        self._onion_next: list[QImage] = []

        self._zoom: float = 1.0
        self._auto_fit: bool = True
        self._pan: QPointF = QPointF(0.0, 0.0)

        self._dragging_pan: bool = False
        self._last_mouse_pos: QPoint = QPoint()
        self._drag_hover: bool = False

        # View options
        self._bg_mode: str = "checker"  # "checker" | "dark" | "black" | "white" | "green" | "custom"
        self._custom_bg_color: QColor = QColor("#1E293B")
        self._pixel_art_mode: bool = False
        self._channel_mode: str = "rgba"  # "rgba" | "rgb" | "alpha"
        self._onion_enabled: bool = False
        self._flip_h: bool = False
        self._flip_v: bool = False
        self._show_guides: bool = False
        self._show_hud: bool = True
        self._hud_lines: list[str] = []

        self._checker_tile = self._build_checker_tile()

    @staticmethod
    def _build_checker_tile(size: int = 16) -> QPixmap:
        pm = QPixmap(size * 2, size * 2)
        p = QPainter(pm)
        c1 = QColor("#2A2F3A")
        c2 = QColor("#1E222B")
        p.fillRect(0, 0, size, size, c1)
        p.fillRect(size, size, size, size, c1)
        p.fillRect(size, 0, size, size, c2)
        p.fillRect(0, size, size, size, c2)
        p.end()
        return pm

    # --- Public API ---
    def set_frame_image(
        self,
        image: Optional[QImage],
        onion_prev: Optional[list[QImage]] = None,
        onion_next: Optional[list[QImage]] = None,
    ) -> None:
        first_load = self._image is None and image is not None
        self._image = image
        self._onion_prev = onion_prev or []
        self._onion_next = onion_next or []
        if first_load or self._auto_fit:
            self._compute_fit_zoom()
        self.update()

    def set_hud_lines(self, lines: list[str]) -> None:
        self._hud_lines = lines
        self.update()

    def set_bg_mode(self, mode: str, custom_color: Optional[QColor] = None) -> None:
        self._bg_mode = mode
        if custom_color is not None and custom_color.isValid():
            self._custom_bg_color = custom_color
        self.update()

    def cycle_bg_mode(self) -> str:
        order = ["checker", "dark", "black", "white", "green"]
        nxt = order[(order.index(self._bg_mode) + 1) % len(order)] if self._bg_mode in order else "checker"
        self._bg_mode = nxt
        self.update()
        return nxt

    def set_pixel_art_mode(self, enabled: bool) -> None:
        self._pixel_art_mode = bool(enabled)
        self.update()

    def set_channel_mode(self, mode: str) -> None:
        if mode in ("rgba", "rgb", "alpha"):
            self._channel_mode = mode
            self.update()

    def set_onion_enabled(self, enabled: bool) -> None:
        self._onion_enabled = bool(enabled)
        self.update()

    def set_flip_h(self, enabled: bool) -> None:
        self._flip_h = bool(enabled)
        self.update()

    def set_flip_v(self, enabled: bool) -> None:
        self._flip_v = bool(enabled)
        self.update()

    def set_show_guides(self, enabled: bool) -> None:
        self._show_guides = bool(enabled)
        self.update()

    def set_show_hud(self, enabled: bool) -> None:
        self._show_hud = bool(enabled)
        self.update()

    def fit_to_window(self) -> None:
        self._auto_fit = True
        self._pan = QPointF(0.0, 0.0)
        self._compute_fit_zoom()
        self.update()

    def reset_actual_size(self) -> None:
        self._auto_fit = False
        self._zoom = 1.0
        self._pan = QPointF(0.0, 0.0)
        self.zoom_changed.emit(self._zoom)
        self.update()

    @property
    def zoom(self) -> float:
        return self._zoom

    def _compute_fit_zoom(self) -> None:
        if self._image is None or self._image.isNull():
            return
        margin = 36
        avail_w = max(40, self.width() - margin)
        avail_h = max(40, self.height() - margin)
        img_w = max(1, self._image.width())
        img_h = max(1, self._image.height())
        self._zoom = min(avail_w / img_w, avail_h / img_h)
        self.zoom_changed.emit(self._zoom)

    def _prepare_channel_image(self, img: QImage) -> QImage:
        if self._channel_mode == "rgba":
            return img
        if self._channel_mode == "rgb":
            return img.convertToFormat(QImage.Format.Format_RGB32)
        if self._channel_mode == "alpha":
            if not img.hasAlphaChannel():
                white = QImage(img.size(), QImage.Format.Format_Grayscale8)
                white.fill(Qt.GlobalColor.white)
                return white
            return img.convertToFormat(QImage.Format.Format_Alpha8)
        return img

    @staticmethod
    def _tint_onion_image(img: QImage, tint: QColor) -> QImage:
        tinted = img.convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)
        p = QPainter(tinted)
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceAtop)
        p.fillRect(tinted.rect(), tint)
        p.end()
        return tinted

    def render_composited_snapshot(self) -> Optional[QImage]:
        """Render current frame with active background/channel/flip settings for snapshot saving."""
        if self._image is None or self._image.isNull():
            return None
        out = QImage(self._image.size(), QImage.Format.Format_ARGB32)
        out.fill(Qt.GlobalColor.transparent)
        p = QPainter(out)
        if self._bg_mode == "dark":
            p.fillRect(out.rect(), QColor("#1F242D"))
        elif self._bg_mode == "black":
            p.fillRect(out.rect(), QColor("#000000"))
        elif self._bg_mode == "white":
            p.fillRect(out.rect(), QColor("#FFFFFF"))
        elif self._bg_mode == "green":
            p.fillRect(out.rect(), QColor("#00B140"))
        elif self._bg_mode == "custom":
            p.fillRect(out.rect(), self._custom_bg_color)

        img = self._prepare_channel_image(self._image)
        if self._flip_h or self._flip_v:
            img = img.mirrored(self._flip_h, self._flip_v)
        p.drawImage(0, 0, img)
        p.end()
        return out

    # --- Qt Events ---
    def resizeEvent(self, event) -> None:  # type: ignore[override]
        super().resizeEvent(event)
        if self._auto_fit:
            self._compute_fit_zoom()

    def wheelEvent(self, event: QWheelEvent) -> None:
        if self._image is None or self._image.isNull():
            return
        delta = event.angleDelta().y()
        if delta == 0:
            return
        factor = 1.15 if delta > 0 else (1.0 / 1.15)
        old_zoom = self._zoom
        new_zoom = max(0.05, min(32.0, old_zoom * factor))
        if abs(new_zoom - old_zoom) < 1e-6:
            return

        # Zoom anchored under mouse cursor
        cursor = event.position()
        center = QPointF(self.width() / 2.0, self.height() / 2.0) + self._pan
        rel = cursor - center
        self._pan -= rel * (new_zoom / old_zoom - 1.0)
        self._zoom = new_zoom
        self._auto_fit = False
        self.zoom_changed.emit(self._zoom)
        self.update()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if self._image is None:
            if event.button() == Qt.MouseButton.LeftButton:
                self.open_file_requested.emit()
            return
        if event.button() in (Qt.MouseButton.MiddleButton, Qt.MouseButton.LeftButton):
            self._dragging_pan = True
            self._last_mouse_pos = event.position().toPoint()
            self.setCursor(Qt.CursorShape.ClosedHandCursor)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._dragging_pan:
            pos = event.position().toPoint()
            delta = pos - self._last_mouse_pos
            self._last_mouse_pos = pos
            self._pan += QPointF(delta.x(), delta.y())
            self._auto_fit = False
            self.update()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if self._dragging_pan:
            self._dragging_pan = False
            self.unsetCursor()

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        if self._image is not None:
            self.fit_to_window()

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasUrls():
            self._drag_hover = True
            event.acceptProposedAction()
            self.update()
        else:
            event.ignore()

    def dragLeaveEvent(self, event: QDragLeaveEvent) -> None:
        self._drag_hover = False
        self.update()

    def dropEvent(self, event: QDropEvent) -> None:
        self._drag_hover = False
        self.update()
        urls = event.mimeData().urls()
        paths = [Path(u.toLocalFile()) for u in urls if u.isLocalFile()]
        if paths:
            event.acceptProposedAction()
            self.files_dropped.emit(paths)

    # --- Painting ---
    def paintEvent(self, event) -> None:  # type: ignore[override]
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("#0F1116"))

        if self._image is None or self._image.isNull():
            self._paint_empty_state(p)
        else:
            self._paint_frame(p)
            if self._show_hud and self._hud_lines:
                self._paint_hud(p)

        if self._drag_hover:
            self._paint_drop_overlay(p)

        p.end()

    def _paint_empty_state(self, p: QPainter) -> None:
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w, h = self.width(), self.height()
        box_w = min(480, w - 60)
        box_h = min(240, h - 60)
        box = QRectF((w - box_w) / 2, (h - box_h) / 2, box_w, box_h)

        pen = QPen(QColor("#3B82F6" if self._drag_hover else "#334155"), 2, Qt.PenStyle.DashLine)
        p.setPen(pen)
        p.setBrush(QColor("#161A22"))
        p.drawRoundedRect(box, 14, 14)

        title_font = QFont("SF Pro Display", 16, QFont.Weight.DemiBold)
        p.setFont(title_font)
        p.setPen(QColor("#F3F4F6"))
        p.drawText(
            QRectF(box.left(), box.top() + 56, box.width(), 34),
            Qt.AlignmentFlag.AlignCenter,
            "拖拽任意一张序列帧到此处",
        )

        sub_font = QFont("SF Pro Text", 12)
        p.setFont(sub_font)
        p.setPen(QColor("#9CA3AF"))
        p.drawText(
            QRectF(box.left() + 24, box.top() + 98, box.width() - 48, 56),
            Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap,
            "自动识别同目录完整序列 · 支持拖拽文件夹或音频文件\n支持 PNG / JPG / WebP / TGA / TIFF 等格式",
        )

        hint_font = QFont("SF Pro Text", 11)
        p.setFont(hint_font)
        p.setPen(QColor("#60A5FA"))
        p.drawText(
            QRectF(box.left(), box.bottom() - 52, box.width(), 28),
            Qt.AlignmentFlag.AlignCenter,
            "点击此处或按 Cmd+O 手动导入单帧",
        )

    def _paint_frame(self, p: QPainter) -> None:
        assert self._image is not None
        img_w = self._image.width()
        img_h = self._image.height()
        draw_w = img_w * self._zoom
        draw_h = img_h * self._zoom

        cx = self.width() / 2.0 + self._pan.x()
        cy = self.height() / 2.0 + self._pan.y()
        target_rect = QRectF(cx - draw_w / 2.0, cy - draw_h / 2.0, draw_w, draw_h)

        # Draw frame viewport background
        p.save()
        p.setClipRect(target_rect)
        if self._bg_mode == "checker":
            p.fillRect(target_rect, QBrush(self._checker_tile))
        elif self._bg_mode == "dark":
            p.fillRect(target_rect, QColor("#1F242D"))
        elif self._bg_mode == "black":
            p.fillRect(target_rect, QColor("#000000"))
        elif self._bg_mode == "white":
            p.fillRect(target_rect, QColor("#FFFFFF"))
        elif self._bg_mode == "green":
            p.fillRect(target_rect, QColor("#00B140"))
        elif self._bg_mode == "custom":
            p.fillRect(target_rect, self._custom_bg_color)
        p.restore()

        # Subtle frame border
        p.setPen(QPen(QColor("#2F3646"), 1))
        p.drawRect(target_rect)

        p.save()
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, not self._pixel_art_mode)
        if self._flip_h or self._flip_v:
            p.translate(cx, cy)
            p.scale(-1.0 if self._flip_h else 1.0, -1.0 if self._flip_v else 1.0)
            p.translate(-cx, -cy)

        # Onion skin layers behind current frame
        if self._onion_enabled and self._channel_mode == "rgba":
            for idx, prev_img in enumerate(self._onion_prev):
                opacity = max(0.12, 0.36 - idx * 0.12)
                p.setOpacity(opacity)
                tinted = self._tint_onion_image(prev_img, QColor(239, 68, 68, 120))
                p.drawImage(target_rect, tinted)
            for idx, next_img in enumerate(self._onion_next):
                opacity = max(0.12, 0.36 - idx * 0.12)
                p.setOpacity(opacity)
                tinted = self._tint_onion_image(next_img, QColor(56, 189, 248, 120))
                p.drawImage(target_rect, tinted)
            p.setOpacity(1.0)

        display_img = self._prepare_channel_image(self._image)
        p.drawImage(target_rect, display_img)
        p.restore()

        # Optional composition guides (rule of thirds + center crosshair)
        if self._show_guides:
            p.save()
            p.setPen(QPen(QColor(255, 255, 255, 70), 1, Qt.PenStyle.DashLine))
            for frac in (1.0 / 3.0, 2.0 / 3.0):
                x = target_rect.left() + target_rect.width() * frac
                y = target_rect.top() + target_rect.height() * frac
                p.drawLine(QPointF(x, target_rect.top()), QPointF(x, target_rect.bottom()))
                p.drawLine(QPointF(target_rect.left(), y), QPointF(target_rect.right(), y))
            # Center crosshair
            p.setPen(QPen(QColor(59, 130, 246, 140), 1))
            p.drawLine(QPointF(cx - 12, cy), QPointF(cx + 12, cy))
            p.drawLine(QPointF(cx, cy - 12), QPointF(cx, cy + 12))
            p.restore()

    def _paint_hud(self, p: QPainter) -> None:
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        font = QFont("SF Mono", 11)
        p.setFont(font)
        fm = p.fontMetrics()
        max_w = max(fm.horizontalAdvance(line) for line in self._hud_lines)
        line_h = fm.height() + 3
        box_rect = QRectF(14, 14, max_w + 22, len(self._hud_lines) * line_h + 14)

        p.setBrush(QColor(15, 18, 25, 195))
        p.setPen(QPen(QColor(59, 68, 86, 180), 1))
        p.drawRoundedRect(box_rect, 7, 7)

        p.setPen(QColor("#E5E7EB"))
        y = box_rect.top() + 8 + fm.ascent()
        for idx, line in enumerate(self._hud_lines):
            if idx == 0:
                p.setPen(QColor("#93C5FD"))
            else:
                p.setPen(QColor("#D1D5DB"))
            p.drawText(QPointF(box_rect.left() + 11, y), line)
            y += line_h
        p.restore()

    def _paint_drop_overlay(self, p: QPainter) -> None:
        p.save()
        p.fillRect(self.rect(), QColor(37, 99, 235, 38))
        p.setPen(QPen(QColor("#60A5FA"), 3, Qt.PenStyle.DashLine))
        p.drawRoundedRect(self.rect().adjusted(8, 8, -8, -8), 10, 10)
        p.restore()
