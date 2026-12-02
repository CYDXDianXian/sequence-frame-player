"""Right-side studio inspector panel for sequence metadata, playback, audio, and export settings."""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QCheckBox,
    QColorDialog,
    QComboBox,
    QDoubleSpinBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSlider,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from app.core.exporter import FORMAT_SPECS
from app.core.models import AudioTrackInfo, SequenceInfo


FPS_PRESETS = [8, 12, 15, 24, 25, 30, 60]


class InspectorPanel(QFrame):
    """Scrollable right sidebar grouping sequence, playback, view, audio, and export controls."""

    # Sequence signals
    sequence_selected = Signal(int)
    gap_fill_toggled = Signal(bool)

    # Playback signals
    fps_changed = Signal(float)
    speed_changed = Signal(float)
    play_mode_changed = Signal(str)
    reverse_toggled = Signal(bool)
    loop_in_out_toggled = Signal(bool)

    # Canvas inspection signals
    bg_mode_changed = Signal(str, object)  # mode, Optional[QColor]
    channel_mode_changed = Signal(str)
    pixel_art_toggled = Signal(bool)
    onion_changed = Signal(bool, int)
    flip_h_toggled = Signal(bool)
    flip_v_toggled = Signal(bool)
    guides_toggled = Signal(bool)

    # Audio signals
    import_audio_requested = Signal()
    clear_audio_requested = Signal()
    audio_volume_changed = Signal(float)
    audio_mute_toggled = Signal(bool)
    audio_sync_mode_changed = Signal(str)
    audio_offset_changed = Signal(float)
    audio_loop_toggled = Signal(bool)

    # Range & Export signals
    range_spin_changed = Signal(int, int)  # 0-based in_idx, out_idx
    set_in_current_requested = Signal()
    set_out_current_requested = Signal()
    reset_range_requested = Signal()
    export_requested = Signal()

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("InspectorContainer")
        self.setFixedWidth(346)

        self._matte_color = QColor("#000000")
        self._canvas_custom_color = QColor("#1E293B")
        self._fps_buttons: dict[int, QPushButton] = {}
        self._block_signals = False
        self._current_fps: float = 24.0

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        outer.addWidget(scroll)

        content = QWidget()
        content.setObjectName("InspectorContent")
        scroll.setWidget(content)
        self._layout = QVBoxLayout(content)
        self._layout.setContentsMargins(10, 10, 10, 14)
        self._layout.setSpacing(10)

        self._build_sequence_card()
        self._build_playback_view_card()
        self._build_audio_card()
        self._build_export_card()
        self._layout.addStretch(1)

    @staticmethod
    def _make_card(title: str) -> tuple[QFrame, QVBoxLayout]:
        card = QFrame()
        card.setObjectName("CardFrame")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(10, 9, 10, 10)
        lay.setSpacing(7)
        lbl = QLabel(title)
        lbl.setObjectName("SectionTitle")
        lay.addWidget(lbl)
        return card, lay

    # --- Card 1: Sequence Info ---
    def _build_sequence_card(self) -> None:
        card, lay = self._make_card("序列信息")

        self.seq_combo = QComboBox()
        self.seq_combo.setToolTip("同目录检测到多组序列时可在此切换")
        self.seq_combo.currentIndexChanged.connect(self._on_seq_combo_changed)
        lay.addWidget(self.seq_combo)

        self.seq_meta_label = QLabel("未加载序列")
        self.seq_meta_label.setObjectName("MutedLabel")
        self.seq_meta_label.setWordWrap(True)
        lay.addWidget(self.seq_meta_label)

        self.missing_badge = QLabel("")
        self.missing_badge.setObjectName("WarningBadge")
        self.missing_badge.setWordWrap(True)
        self.missing_badge.setVisible(False)
        lay.addWidget(self.missing_badge)

        self.gap_fill_check = QCheckBox("缺帧时按帧号补齐（保持上一帧）")
        self.gap_fill_check.setVisible(False)
        self.gap_fill_check.toggled.connect(self.gap_fill_toggled.emit)
        lay.addWidget(self.gap_fill_check)

        self._layout.addWidget(card)

    # --- Card 2: Playback & View Inspection ---
    def _build_playback_view_card(self) -> None:
        card, lay = self._make_card("播放帧率与画布检视")

        fps_row = QHBoxLayout()
        fps_row.addWidget(QLabel("帧率 (FPS)"))
        self.fps_spin = QDoubleSpinBox()
        self.fps_spin.setRange(0.5, 240.0)
        self.fps_spin.setDecimals(3)
        self.fps_spin.setSingleStep(1.0)
        self.fps_spin.setValue(24.0)
        self.fps_spin.valueChanged.connect(self._on_fps_spin_changed)
        fps_row.addWidget(self.fps_spin, 1)
        lay.addLayout(fps_row)

        chips_row = QHBoxLayout()
        chips_row.setSpacing(4)
        for preset in FPS_PRESETS:
            btn = QPushButton(str(preset))
            btn.setObjectName("ChipButton")
            btn.setCheckable(True)
            btn.setChecked(preset == 24)
            btn.clicked.connect(lambda _checked=False, p=preset: self.set_fps_value(float(p), emit=True))
            self._fps_buttons[preset] = btn
            chips_row.addWidget(btn)
        lay.addLayout(chips_row)

        mode_grid = QGridLayout()
        mode_grid.setSpacing(6)
        mode_grid.addWidget(QLabel("倍速"), 0, 0)
        self.speed_combo = QComboBox()
        for label, val in [("0.25x", 0.25), ("0.5x", 0.5), ("1.0x", 1.0), ("1.5x", 1.5), ("2.0x", 2.0)]:
            self.speed_combo.addItem(label, val)
        self.speed_combo.setCurrentIndex(2)
        self.speed_combo.currentIndexChanged.connect(
            lambda: self.speed_changed.emit(float(self.speed_combo.currentData()))
        )
        mode_grid.addWidget(self.speed_combo, 0, 1)

        mode_grid.addWidget(QLabel("模式"), 0, 2)
        self.play_mode_combo = QComboBox()
        self.play_mode_combo.addItem("循环", "loop")
        self.play_mode_combo.addItem("单次", "once")
        self.play_mode_combo.addItem("往返乒乓", "pingpong")
        self.play_mode_combo.currentIndexChanged.connect(
            lambda: self.play_mode_changed.emit(str(self.play_mode_combo.currentData()))
        )
        mode_grid.addWidget(self.play_mode_combo, 0, 3)
        lay.addLayout(mode_grid)

        play_opts = QHBoxLayout()
        self.loop_in_out_check = QCheckBox("仅在入出点区间循环")
        self.loop_in_out_check.setChecked(True)
        self.loop_in_out_check.toggled.connect(self.loop_in_out_toggled.emit)
        self.reverse_check = QCheckBox("倒放")
        self.reverse_check.toggled.connect(self.reverse_toggled.emit)
        play_opts.addWidget(self.loop_in_out_check)
        play_opts.addWidget(self.reverse_check)
        lay.addLayout(play_opts)

        # Canvas inspection options
        view_grid = QGridLayout()
        view_grid.setSpacing(6)
        view_grid.addWidget(QLabel("画布背景"), 0, 0)
        self.bg_combo = QComboBox()
        self.bg_combo.addItem("透明棋盘格", "checker")
        self.bg_combo.addItem("深灰", "dark")
        self.bg_combo.addItem("纯黑", "black")
        self.bg_combo.addItem("纯白", "white")
        self.bg_combo.addItem("绿幕", "green")
        self.bg_combo.addItem("自定义色...", "custom")
        self.bg_combo.currentIndexChanged.connect(self._on_bg_combo_changed)
        view_grid.addWidget(self.bg_combo, 0, 1)

        view_grid.addWidget(QLabel("通道"), 1, 0)
        self.channel_combo = QComboBox()
        self.channel_combo.addItem("RGBA 正常", "rgba")
        self.channel_combo.addItem("仅 RGB（忽略透明）", "rgb")
        self.channel_combo.addItem("Alpha 透明蒙版", "alpha")
        self.channel_combo.currentIndexChanged.connect(
            lambda: self.channel_mode_changed.emit(str(self.channel_combo.currentData()))
        )
        view_grid.addWidget(self.channel_combo, 1, 1)
        lay.addLayout(view_grid)

        onion_row = QHBoxLayout()
        self.onion_check = QCheckBox("洋葱皮重影")
        self.onion_check.toggled.connect(self._emit_onion)
        self.onion_spin = QSpinBox()
        self.onion_spin.setRange(1, 3)
        self.onion_spin.setValue(1)
        self.onion_spin.setPrefix("前后 ")
        self.onion_spin.setSuffix(" 帧")
        self.onion_spin.valueChanged.connect(self._emit_onion)
        onion_row.addWidget(self.onion_check)
        onion_row.addWidget(self.onion_spin)
        lay.addLayout(onion_row)

        toggles_row = QHBoxLayout()
        self.pixel_art_check = QCheckBox("像素邻近采样")
        self.pixel_art_check.toggled.connect(self.pixel_art_toggled.emit)
        self.guides_check = QCheckBox("辅助线")
        self.guides_check.toggled.connect(self.guides_toggled.emit)
        toggles_row.addWidget(self.pixel_art_check)
        toggles_row.addWidget(self.guides_check)
        lay.addLayout(toggles_row)

        flip_row = QHBoxLayout()
        self.flip_h_btn = QPushButton("水平镜像 (H)")
        self.flip_h_btn.setCheckable(True)
        self.flip_h_btn.toggled.connect(self.flip_h_toggled.emit)
        self.flip_v_btn = QPushButton("垂直镜像")
        self.flip_v_btn.setCheckable(True)
        self.flip_v_btn.toggled.connect(self.flip_v_toggled.emit)
        flip_row.addWidget(self.flip_h_btn)
        flip_row.addWidget(self.flip_v_btn)
        lay.addLayout(flip_row)

        self._layout.addWidget(card)

    # --- Card 3: Audio Track ---
    def _build_audio_card(self) -> None:
        card, lay = self._make_card("音频轨道（预览与导出合成）")

        btn_row = QHBoxLayout()
        self.import_audio_btn = QPushButton("选择音频文件")
        self.import_audio_btn.clicked.connect(self.import_audio_requested.emit)
        self.clear_audio_btn = QPushButton("移除")
        self.clear_audio_btn.setEnabled(False)
        self.clear_audio_btn.clicked.connect(self.clear_audio_requested.emit)
        btn_row.addWidget(self.import_audio_btn, 1)
        btn_row.addWidget(self.clear_audio_btn)
        lay.addLayout(btn_row)

        self.audio_info_label = QLabel("未添加音频（可直接拖入 MP3 / WAV / M4A 等）")
        self.audio_info_label.setObjectName("MutedLabel")
        self.audio_info_label.setWordWrap(True)
        lay.addWidget(self.audio_info_label)

        vol_row = QHBoxLayout()
        self.mute_btn = QPushButton("静音")
        self.mute_btn.setObjectName("ChipButton")
        self.mute_btn.setCheckable(True)
        self.mute_btn.toggled.connect(self.audio_mute_toggled.emit)
        self.vol_slider = QSlider(Qt.Orientation.Horizontal)
        self.vol_slider.setRange(0, 100)
        self.vol_slider.setValue(85)
        self.vol_slider.valueChanged.connect(lambda v: self.audio_volume_changed.emit(v / 100.0))
        self.vol_label = QLabel("85%")
        self.vol_label.setFixedWidth(34)
        self.vol_slider.valueChanged.connect(lambda v: self.vol_label.setText(f"{v}%"))
        vol_row.addWidget(self.mute_btn)
        vol_row.addWidget(self.vol_slider, 1)
        vol_row.addWidget(self.vol_label)
        lay.addLayout(vol_row)

        sync_row = QHBoxLayout()
        sync_row.addWidget(QLabel("对齐策略"))
        self.audio_sync_combo = QComboBox()
        self.audio_sync_combo.addItem("从头贴合导出区间", "fit_range")
        self.audio_sync_combo.addItem("按全局时间轴同步截取", "timeline_sync")
        self.audio_sync_combo.currentIndexChanged.connect(
            lambda: self.audio_sync_mode_changed.emit(str(self.audio_sync_combo.currentData()))
        )
        sync_row.addWidget(self.audio_sync_combo, 1)
        lay.addLayout(sync_row)

        offset_row = QHBoxLayout()
        offset_row.addWidget(QLabel("音频偏移"))
        self.audio_offset_spin = QDoubleSpinBox()
        self.audio_offset_spin.setRange(-600.0, 600.0)
        self.audio_offset_spin.setDecimals(2)
        self.audio_offset_spin.setSingleStep(0.1)
        self.audio_offset_spin.setSuffix(" 秒")
        self.audio_offset_spin.setToolTip("正值表示跳过音频开头若干秒；负值表示延迟音频进入")
        self.audio_offset_spin.valueChanged.connect(self.audio_offset_changed.emit)
        offset_row.addWidget(self.audio_offset_spin, 1)
        lay.addLayout(offset_row)

        self.audio_loop_check = QCheckBox("音频短于导出视频时自动循环")
        self.audio_loop_check.toggled.connect(self.audio_loop_toggled.emit)
        lay.addWidget(self.audio_loop_check)

        self._layout.addWidget(card)

    # --- Card 4: Sub-range & Video Export ---
    def _build_export_card(self) -> None:
        card, lay = self._make_card("导出区间与视频编码")

        range_grid = QGridLayout()
        range_grid.setSpacing(6)
        range_grid.addWidget(QLabel("起始帧 (In)"), 0, 0)
        self.in_spin = QSpinBox()
        self.in_spin.setRange(1, 1)
        self.in_spin.valueChanged.connect(self._on_range_spin_changed)
        range_grid.addWidget(self.in_spin, 0, 1)

        range_grid.addWidget(QLabel("结束帧 (Out)"), 0, 2)
        self.out_spin = QSpinBox()
        self.out_spin.setRange(1, 1)
        self.out_spin.valueChanged.connect(self._on_range_spin_changed)
        range_grid.addWidget(self.out_spin, 0, 3)
        lay.addLayout(range_grid)

        quick_range = QHBoxLayout()
        quick_range.setSpacing(4)
        b_in = QPushButton("设为入点 (I)")
        b_in.setObjectName("ChipButton")
        b_in.clicked.connect(self.set_in_current_requested.emit)
        b_out = QPushButton("设为出点 (O)")
        b_out.setObjectName("ChipButton")
        b_out.clicked.connect(self.set_out_current_requested.emit)
        b_reset = QPushButton("全片 (R)")
        b_reset.setObjectName("ChipButton")
        b_reset.clicked.connect(self.reset_range_requested.emit)
        quick_range.addWidget(b_in)
        quick_range.addWidget(b_out)
        quick_range.addWidget(b_reset)
        lay.addLayout(quick_range)

        self.range_summary_label = QLabel("导出区间：0 帧 · 预计时长 0.00 秒")
        self.range_summary_label.setObjectName("InfoBadge")
        lay.addWidget(self.range_summary_label)

        fmt_grid = QGridLayout()
        fmt_grid.setSpacing(6)
        fmt_grid.addWidget(QLabel("输出格式"), 0, 0)
        self.format_combo = QComboBox()
        for fmt_id, spec in FORMAT_SPECS.items():
            self.format_combo.addItem(str(spec["label"]), fmt_id)
        self.format_combo.currentIndexChanged.connect(self._update_export_option_visibility)
        fmt_grid.addWidget(self.format_combo, 0, 1)

        fmt_grid.addWidget(QLabel("画质档位"), 1, 0)
        self.quality_combo = QComboBox()
        self.quality_combo.addItem("极高画质", "lossless")
        self.quality_combo.addItem("高质量 (推荐)", "high")
        self.quality_combo.addItem("标准平衡", "medium")
        self.quality_combo.addItem("轻体积预览", "compact")
        self.quality_combo.setCurrentIndex(1)
        fmt_grid.addWidget(self.quality_combo, 1, 1)

        fmt_grid.addWidget(QLabel("输出缩放"), 2, 0)
        self.scale_spin = QSpinBox()
        self.scale_spin.setRange(25, 200)
        self.scale_spin.setSingleStep(25)
        self.scale_spin.setValue(100)
        self.scale_spin.setSuffix("%")
        fmt_grid.addWidget(self.scale_spin, 2, 1)
        lay.addLayout(fmt_grid)

        alpha_row = QHBoxLayout()
        self.preserve_alpha_check = QCheckBox("保留 Alpha 透明通道")
        self.preserve_alpha_check.setChecked(True)
        self.preserve_alpha_check.toggled.connect(self._update_export_option_visibility)
        alpha_row.addWidget(self.preserve_alpha_check)
        lay.addLayout(alpha_row)

        matte_row = QHBoxLayout()
        self.matte_label = QLabel("透明背景填充色")
        self.matte_btn = QPushButton("#000000")
        self.matte_btn.clicked.connect(self._pick_matte_color)
        self._refresh_matte_button()
        matte_row.addWidget(self.matte_label)
        matte_row.addWidget(self.matte_btn, 1)
        lay.addLayout(matte_row)

        self.export_btn = QPushButton("导出所选区间视频 (Cmd+E)")
        self.export_btn.setObjectName("PrimaryButton")
        self.export_btn.setEnabled(False)
        self.export_btn.clicked.connect(self.export_requested.emit)
        lay.addWidget(self.export_btn)

        self._update_export_option_visibility()
        self._layout.addWidget(card)

    # --- Internal Slots ---
    def _on_seq_combo_changed(self, idx: int) -> None:
        if not self._block_signals and idx >= 0:
            self.sequence_selected.emit(idx)

    def _on_fps_spin_changed(self, value: float) -> None:
        self._current_fps = value
        for preset, btn in self._fps_buttons.items():
            btn.setChecked(abs(value - preset) < 0.01)
        self._refresh_range_summary()
        if not self._block_signals:
            self.fps_changed.emit(value)

    def _on_bg_combo_changed(self) -> None:
        mode = str(self.bg_combo.currentData())
        if mode == "custom":
            picked = QColorDialog.getColor(self._canvas_custom_color, self, "选择画布背景色")
            if picked.isValid():
                self._canvas_custom_color = picked
            self.bg_mode_changed.emit("custom", self._canvas_custom_color)
        else:
            self.bg_mode_changed.emit(mode, None)

    def _emit_onion(self) -> None:
        self.onion_changed.emit(self.onion_check.isChecked(), self.onion_spin.value())

    def _on_range_spin_changed(self) -> None:
        if self._block_signals:
            return
        in_val = self.in_spin.value()
        out_val = self.out_spin.value()
        if in_val > out_val:
            if self.sender() is self.in_spin:
                self._block_signals = True
                self.out_spin.setValue(in_val)
                out_val = in_val
                self._block_signals = False
            else:
                self._block_signals = True
                self.in_spin.setValue(out_val)
                in_val = out_val
                self._block_signals = False
        self._refresh_range_summary()
        self.range_spin_changed.emit(in_val - 1, out_val - 1)

    def _update_export_option_visibility(self) -> None:
        fmt_id = str(self.format_combo.currentData())
        spec = FORMAT_SPECS[fmt_id]
        supports_alpha = bool(spec["supports_alpha"])
        self.preserve_alpha_check.setVisible(supports_alpha)
        need_matte = (not supports_alpha) or (not self.preserve_alpha_check.isChecked())
        self.matte_label.setVisible(need_matte)
        self.matte_btn.setVisible(need_matte)
        self.quality_combo.setEnabled(fmt_id in ("mp4", "webm"))

    def _pick_matte_color(self) -> None:
        picked = QColorDialog.getColor(self._matte_color, self, "选择透明区域填充背景色")
        if picked.isValid():
            self._matte_color = picked
            self._refresh_matte_button()

    def _refresh_matte_button(self) -> None:
        hex_name = self._matte_color.name().upper()
        luma = self._matte_color.red() * 0.299 + self._matte_color.green() * 0.587 + self._matte_color.blue() * 0.114
        fg = "#111827" if luma > 140 else "#F9FAFB"
        self.matte_btn.setText(hex_name)
        self.matte_btn.setStyleSheet(
            f"background-color: {hex_name}; color: {fg}; border: 1px solid #4B5563; border-radius: 5px; padding: 4px;"
        )

    def _refresh_range_summary(self) -> None:
        if not self.export_btn.isEnabled():
            self.range_summary_label.setText("导出区间：0 帧 · 预计时长 0.00 秒")
            return
        count = max(1, self.out_spin.value() - self.in_spin.value() + 1)
        dur = count / max(0.5, self._current_fps)
        self.range_summary_label.setText(
            f"导出区间：第 {self.in_spin.value()}–{self.out_spin.value()} 帧（共 {count} 帧 · {dur:.2f} 秒）"
        )

    # --- Public State Updaters ---
    def set_sequences(self, sequences: list[SequenceInfo], active_index: int) -> None:
        self._block_signals = True
        self.seq_combo.clear()
        for seq in sequences:
            self.seq_combo.addItem(seq.display_label())
        if 0 <= active_index < len(sequences):
            self.seq_combo.setCurrentIndex(active_index)
            self._apply_sequence_meta(sequences[active_index])
        else:
            self.seq_meta_label.setText("未加载序列")
            self.missing_badge.setVisible(False)
            self.gap_fill_check.setVisible(False)
        self._block_signals = False

    def _apply_sequence_meta(self, seq: SequenceInfo) -> None:
        alpha_txt = "含 Alpha 透明通道" if seq.has_alpha else "不透明 RGB"
        res_txt = f"{seq.width} × {seq.height}" if seq.width > 0 else "未知尺寸"
        self.seq_meta_label.setText(
            f"目录：{seq.directory.name}\n分辨率：{res_txt}  |  {alpha_txt}\n"
            f"帧号范围：{seq.start_number} – {seq.end_number}（共 {seq.frame_count} 帧）"
        )
        if seq.missing_frames:
            preview = ", ".join(str(n) for n in seq.missing_frames[:6])
            suffix = " ..." if len(seq.missing_frames) > 6 else ""
            self.missing_badge.setText(f"检测到缺失 {len(seq.missing_frames)} 帧：{preview}{suffix}")
            self.missing_badge.setVisible(True)
            self.gap_fill_check.setVisible(True)
        else:
            self.missing_badge.setVisible(False)
            self.gap_fill_check.setVisible(False)

    def set_range_limits(self, frame_count: int, in_index: int, out_index: int) -> None:
        self._block_signals = True
        has_frames = frame_count > 0
        self.export_btn.setEnabled(has_frames)
        max_val = max(1, frame_count)
        self.in_spin.setRange(1, max_val)
        self.out_spin.setRange(1, max_val)
        self.in_spin.setValue(min(max_val, in_index + 1))
        self.out_spin.setValue(min(max_val, out_index + 1))
        self._block_signals = False
        self._refresh_range_summary()

    def set_fps_value(self, fps: float, emit: bool = False) -> None:
        self._block_signals = not emit
        self.fps_spin.setValue(fps)
        self._block_signals = False
        self._current_fps = fps
        self._refresh_range_summary()

    def set_audio_track(self, track: Optional[AudioTrackInfo]) -> None:
        if track is None:
            self.audio_info_label.setText("未添加音频（可直接拖入 MP3 / WAV / M4A 等）")
            self.clear_audio_btn.setEnabled(False)
        else:
            ch_txt = f"{track.channels}ch" if track.channels else ""
            sr_txt = f"{track.sample_rate}Hz" if track.sample_rate else ""
            self.audio_info_label.setText(
                f"{track.path.name}\n时长 {track.duration_sec:.2f} 秒  |  {track.codec_name.upper()} {sr_txt} {ch_txt}"
            )
            self.clear_audio_btn.setEnabled(True)

    def sync_bg_combo_to_mode(self, mode: str) -> None:
        idx = self.bg_combo.findData(mode)
        if idx >= 0:
            self._block_signals = True
            self.bg_combo.setCurrentIndex(idx)
            self._block_signals = False

    def get_export_options(self) -> dict[str, object]:
        return {
            "format_id": str(self.format_combo.currentData()),
            "quality_preset": str(self.quality_combo.currentData()),
            "scale_percent": int(self.scale_spin.value()),
            "preserve_alpha": bool(self.preserve_alpha_check.isChecked()),
            "bg_color_hex": self._matte_color.name(),
            "audio_sync_mode": str(self.audio_sync_combo.currentData()),
            "audio_offset_sec": float(self.audio_offset_spin.value()),
            "audio_volume": float(self.vol_slider.value()) / 100.0,
            "audio_loop": bool(self.audio_loop_check.isChecked()),
        }
