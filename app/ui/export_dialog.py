"""Modal progress dialog for FFmpeg video export with live progress, log viewer, and Finder reveal."""

from __future__ import annotations

import platform
import subprocess
from pathlib import Path
from typing import Optional

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from app.core.exporter import ExportWorker
from app.core.models import ExportConfig


def reveal_in_file_manager(path: Path) -> None:
    system = platform.system()
    if system == "Darwin":
        subprocess.Popen(["open", "-R", str(path)])
    elif system == "Windows":
        subprocess.Popen(["explorer", "/select,", str(path)])
    else:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path.parent)))


class ExportDialog(QDialog):
    """Displays real-time FFmpeg export progress, expandable log, and post-export actions."""

    def __init__(self, config: ExportConfig, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("导出视频")
        self.setMinimumWidth(520)
        self.setModal(True)

        self._config = config
        self._output_path: Optional[Path] = None
        self._worker = ExportWorker(config, parent=self)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)

        self.title_label = QLabel(f"正在导出：{config.output_path.name}")
        self.title_label.setStyleSheet("font-size: 14px; font-weight: 600; color: #F3F4F6;")
        layout.addWidget(self.title_label)

        self.detail_label = QLabel(
            f"区间：第 {config.in_index + 1}–{config.out_index + 1} 帧（共 {config.export_frame_count} 帧，"
            f"{config.fps:g} FPS，时长 {config.export_duration_sec:.2f} 秒）"
        )
        self.detail_label.setObjectName("MutedLabel")
        layout.addWidget(self.detail_label)

        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, max(1, config.export_frame_count))
        self.progress_bar.setValue(0)
        layout.addWidget(self.progress_bar)

        self.status_label = QLabel("准备序列帧与 FFmpeg 编码管线...")
        self.status_label.setObjectName("MutedLabel")
        layout.addWidget(self.status_label)

        self.toggle_log_btn = QPushButton("显示 FFmpeg 日志")
        self.toggle_log_btn.setCheckable(True)
        self.toggle_log_btn.toggled.connect(self._toggle_log)
        layout.addWidget(self.toggle_log_btn, alignment=Qt.AlignmentFlag.AlignLeft)

        self.log_box = QPlainTextEdit()
        self.log_box.setReadOnly(True)
        self.log_box.setMaximumHeight(180)
        self.log_box.setVisible(False)
        layout.addWidget(self.log_box)

        btn_row = QHBoxLayout()
        btn_row.addStretch(1)

        self.reveal_btn = QPushButton("在 Finder 中显示")
        self.reveal_btn.setVisible(False)
        self.reveal_btn.clicked.connect(self._on_reveal)
        btn_row.addWidget(self.reveal_btn)

        self.open_btn = QPushButton("打开视频预览")
        self.open_btn.setObjectName("PrimaryButton")
        self.open_btn.setVisible(False)
        self.open_btn.clicked.connect(self._on_open_video)
        btn_row.addWidget(self.open_btn)

        self.cancel_btn = QPushButton("取消导出")
        self.cancel_btn.setObjectName("DangerButton")
        self.cancel_btn.clicked.connect(self._on_cancel_or_close)
        btn_row.addWidget(self.cancel_btn)

        layout.addLayout(btn_row)

        self._worker.command_ready.connect(lambda cmd: self.log_box.appendPlainText(f"$ {cmd}\n"))
        self._worker.log_line.connect(self.log_box.appendPlainText)
        self._worker.progress_changed.connect(self._on_progress)
        self._worker.finished_ok.connect(self._on_finished)
        self._worker.failed.connect(self._on_failed)
        self._worker.cancelled.connect(self._on_cancelled)

    def start_export(self) -> None:
        self._worker.start()

    def _toggle_log(self, checked: bool) -> None:
        self.log_box.setVisible(checked)
        self.toggle_log_btn.setText("隐藏 FFmpeg 日志" if checked else "显示 FFmpeg 日志")
        self.adjustSize()

    def _on_progress(self, current: int, total: int, elapsed: float) -> None:
        self.progress_bar.setMaximum(max(1, total))
        self.progress_bar.setValue(current)
        pct = (current / max(1, total)) * 100.0
        eta_txt = ""
        if current > 0 and current < total and elapsed > 0.2:
            eta = elapsed * (total - current) / current
            eta_txt = f" · 预计剩余 {eta:.1f}s"
        self.status_label.setText(f"已编码 {current} / {total} 帧 ({pct:.0f}%) · 已耗时 {elapsed:.1f}s{eta_txt}")

    def _on_finished(self, output_path: Path) -> None:
        self._output_path = output_path
        size_mb = output_path.stat().st_size / (1024 * 1024) if output_path.exists() else 0.0
        self.title_label.setText("导出完成")
        self.status_label.setText(f"已保存至：{output_path}（{size_mb:.2f} MB）")
        self.reveal_btn.setVisible(True)
        self.open_btn.setVisible(True)
        self.cancel_btn.setObjectName("")
        self.cancel_btn.setText("关闭")
        self.cancel_btn.style().unpolish(self.cancel_btn)
        self.cancel_btn.style().polish(self.cancel_btn)

    def _on_failed(self, err: str) -> None:
        self.title_label.setText("导出失败")
        self.status_label.setText(err)
        self.toggle_log_btn.setChecked(True)
        self.cancel_btn.setText("关闭")

    def _on_cancelled(self) -> None:
        self.title_label.setText("已取消导出")
        self.status_label.setText("临时文件与未完成输出已自动清理。")
        self.cancel_btn.setText("关闭")

    def _on_reveal(self) -> None:
        if self._output_path:
            reveal_in_file_manager(self._output_path)

    def _on_open_video(self) -> None:
        if self._output_path:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(self._output_path)))

    def _on_cancel_or_close(self) -> None:
        if self._worker.isRunning():
            self.status_label.setText("正在停止 FFmpeg 进程...")
            self._worker.request_cancel()
            self.cancel_btn.setEnabled(False)
        else:
            self.accept()

    def closeEvent(self, event) -> None:  # type: ignore[override]
        if self._worker.isRunning():
            self._worker.request_cancel()
            self._worker.wait(3000)
        super().closeEvent(event)
