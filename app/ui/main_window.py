"""Main window orchestrating sequence playback, canvas, timeline, audio, and FFmpeg export."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from PySide6.QtCore import QSettings, Qt
from PySide6.QtGui import QAction, QColor, QIcon, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QToolBar,
    QVBoxLayout,
    QWidget,
)

from app.core.audio_controller import AudioController
from app.core.exporter import FORMAT_SPECS
from app.core.frame_cache import FrameCache
from app.core.models import (
    SUPPORTED_AUDIO_EXTS,
    SUPPORTED_IMAGE_EXTS,
    AudioTrackInfo,
    ExportConfig,
    FrameItem,
    SequenceInfo,
)
from app.core.playback_engine import PlaybackEngine
from app.core.sequence_detector import (
    detect_from_dropped_paths,
    detect_sequences_from_file,
    detect_sequences_in_directory,
)
from app.ui.canvas_view import CanvasView
from app.ui.export_dialog import ExportDialog, reveal_in_file_manager
from app.ui.inspector_panel import InspectorPanel
from app.ui.range_timeline import RangeTimeline
from app.utils.paths import find_ffmpeg, get_app_icon_path


class MainWindow(QMainWindow):
    """Studio-grade Sequence Frame Player main window."""

    MAX_RECENT = 8

    def __init__(self, initial_paths: Optional[list[Path]] = None) -> None:
        super().__init__()
        self.setWindowTitle("序列帧播放器 · Sequence Frame Player")
        icon_path = get_app_icon_path()
        if icon_path is not None:
            self.setWindowIcon(QIcon(str(icon_path)))
        self.resize(1340, 840)
        self.setMinimumSize(980, 640)

        self._settings = QSettings("Antigravity", "SequenceFramePlayer")
        self._all_sequences: list[SequenceInfo] = []
        self._active_seq_idx: int = -1
        self._active_frames: list[FrameItem] = []
        self._gap_fill_enabled: bool = False
        self._onion_enabled: bool = False
        self._onion_count: int = 1
        self._actual_fps: float = 0.0

        # Core engines
        self._cache = FrameCache(max_memory_mb=1536, parent=self)
        self._playback = PlaybackEngine(parent=self)
        self._audio = AudioController(parent=self)

        # UI setup
        self._build_menus()
        self._build_toolbar()
        self._build_central_ui()
        self._connect_signals()
        self._setup_shortcuts()
        self._refresh_recent_menu()
        self._update_status_bar()

        if initial_paths:
            self.load_from_paths(initial_paths)

    # --- UI Construction ---
    def _build_menus(self) -> None:
        mb = self.menuBar()

        file_menu = mb.addMenu("文件")
        act_open_frame = QAction("导入单帧（自动识别序列）...", self)
        act_open_frame.setShortcut(QKeySequence("Ctrl+O"))
        act_open_frame.triggered.connect(self.open_single_frame_dialog)
        file_menu.addAction(act_open_frame)

        act_open_dir = QAction("导入序列文件夹...", self)
        act_open_dir.setShortcut(QKeySequence("Ctrl+Shift+O"))
        act_open_dir.triggered.connect(self.open_folder_dialog)
        file_menu.addAction(act_open_dir)

        act_open_audio = QAction("导入音频轨道...", self)
        act_open_audio.triggered.connect(self.open_audio_dialog)
        file_menu.addAction(act_open_audio)

        self._recent_menu = file_menu.addMenu("最近打开")
        file_menu.addSeparator()

        act_export = QAction("导出所选区间视频...", self)
        act_export.setShortcut(QKeySequence("Ctrl+E"))
        act_export.triggered.connect(self.trigger_export)
        file_menu.addAction(act_export)

        act_snapshot = QAction("保存当前帧快照...", self)
        act_snapshot.setShortcut(QKeySequence("Ctrl+S"))
        act_snapshot.triggered.connect(self.save_current_snapshot)
        file_menu.addAction(act_snapshot)

        act_reveal = QAction("在 Finder 中定位当前帧", self)
        act_reveal.triggered.connect(self.reveal_current_frame)
        file_menu.addAction(act_reveal)

        view_menu = mb.addMenu("视图")
        act_fit = QAction("自适应窗口 (F)", self)
        act_fit.triggered.connect(lambda: self.canvas.fit_to_window())
        view_menu.addAction(act_fit)

        act_100 = QAction("100% 原始尺寸 (1)", self)
        act_100.triggered.connect(lambda: self.canvas.reset_actual_size())
        view_menu.addAction(act_100)

        act_hud = QAction("显示左上角 HUD 信息", self)
        act_hud.setCheckable(True)
        act_hud.setChecked(True)
        act_hud.toggled.connect(lambda checked: self.canvas.set_show_hud(checked))
        view_menu.addAction(act_hud)

    def _build_toolbar(self) -> None:
        tb = QToolBar("主工具栏", self)
        tb.setMovable(False)
        self.addToolBar(tb)

        btn_open_file = QPushButton("导入单帧/序列")
        btn_open_file.clicked.connect(self.open_single_frame_dialog)
        tb.addWidget(btn_open_file)

        btn_open_dir = QPushButton("导入文件夹")
        btn_open_dir.clicked.connect(self.open_folder_dialog)
        tb.addWidget(btn_open_dir)

        btn_audio = QPushButton("添加音频")
        btn_audio.clicked.connect(self.open_audio_dialog)
        tb.addWidget(btn_audio)

        tb.addSeparator()

        btn_fit = QPushButton("自适应 (F)")
        btn_fit.clicked.connect(lambda: self.canvas.fit_to_window())
        tb.addWidget(btn_fit)

        btn_100 = QPushButton("100% (1)")
        btn_100.clicked.connect(lambda: self.canvas.reset_actual_size())
        tb.addWidget(btn_100)

        btn_bg = QPushButton("切换背景 (B)")
        btn_bg.clicked.connect(self._cycle_canvas_bg)
        tb.addWidget(btn_bg)

        btn_reveal = QPushButton("定位当前帧")
        btn_reveal.clicked.connect(self.reveal_current_frame)
        tb.addWidget(btn_reveal)

        btn_snap = QPushButton("存为单帧")
        btn_snap.clicked.connect(self.save_current_snapshot)
        tb.addWidget(btn_snap)

        spacer = QWidget()
        spacer.setMinimumWidth(16)
        from PySide6.QtWidgets import QSizePolicy

        spacer.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        tb.addWidget(spacer)

        self.tb_export_btn = QPushButton("导出视频")
        self.tb_export_btn.setObjectName("PrimaryButton")
        self.tb_export_btn.setEnabled(False)
        self.tb_export_btn.clicked.connect(self.trigger_export)
        tb.addWidget(self.tb_export_btn)

    def _build_central_ui(self) -> None:
        root = QWidget()
        self.setCentralWidget(root)
        main_h = QHBoxLayout(root)
        main_h.setContentsMargins(0, 0, 0, 0)
        main_h.setSpacing(0)

        # Left side: Canvas + Timeline + Transport Bar
        left_col = QWidget()
        left_v = QVBoxLayout(left_col)
        left_v.setContentsMargins(0, 0, 0, 0)
        left_v.setSpacing(0)

        self.canvas = CanvasView()
        left_v.addWidget(self.canvas, 1)

        self.timeline = RangeTimeline()
        left_v.addWidget(self.timeline)

        # Transport bar below timeline
        transport_bar = QWidget()
        transport_bar.setStyleSheet("background-color: #171A21; border-top: 1px solid #252A35;")
        t_lay = QHBoxLayout(transport_bar)
        t_lay.setContentsMargins(14, 8, 14, 8)
        t_lay.setSpacing(8)

        self.btn_goto_in = QPushButton("|◀")
        self.btn_goto_in.setObjectName("TransportButton")
        self.btn_goto_in.setToolTip("跳至入点 (Home)")
        self.btn_goto_in.clicked.connect(lambda: self._playback.seek(self._playback.in_index))

        self.btn_prev = QPushButton("◀")
        self.btn_prev.setObjectName("TransportButton")
        self.btn_prev.setToolTip("上一帧 (←)")
        self.btn_prev.clicked.connect(lambda: self._playback.step(-1))

        self.btn_play = QPushButton("▶ 播放")
        self.btn_play.setObjectName("PlayButton")
        self.btn_play.setMinimumWidth(86)
        self.btn_play.setToolTip("播放 / 暂停 (Space)")
        self.btn_play.clicked.connect(self._playback.toggle_play)

        self.btn_next = QPushButton("▶")
        self.btn_next.setObjectName("TransportButton")
        self.btn_next.setToolTip("下一帧 (→)")
        self.btn_next.clicked.connect(lambda: self._playback.step(1))

        self.btn_goto_out = QPushButton("▶|")
        self.btn_goto_out.setObjectName("TransportButton")
        self.btn_goto_out.setToolTip("跳至出点 (End)")
        self.btn_goto_out.clicked.connect(lambda: self._playback.seek(self._playback.out_index))

        self.timecode_label = QLabel("帧 0 / 0  ·  00:00.00 / 00:00.00")
        self.timecode_label.setStyleSheet(
            'font-family: "SF Mono", "Menlo", monospace; font-size: 12px; color: #E5E7EB; padding-left: 10px;'
        )

        self.zoom_label = QLabel("100%")
        self.zoom_label.setObjectName("MutedLabel")

        t_lay.addWidget(self.btn_goto_in)
        t_lay.addWidget(self.btn_prev)
        t_lay.addWidget(self.btn_play)
        t_lay.addWidget(self.btn_next)
        t_lay.addWidget(self.btn_goto_out)
        t_lay.addWidget(self.timecode_label)
        t_lay.addStretch(1)
        t_lay.addWidget(self.zoom_label)

        left_v.addWidget(transport_bar)
        main_h.addWidget(left_col, 1)

        # Right side: Studio Inspector
        self.inspector = InspectorPanel()
        main_h.addWidget(self.inspector)

    # --- Signal Wiring ---
    def _connect_signals(self) -> None:
        # Canvas
        self.canvas.files_dropped.connect(self.load_from_paths)
        self.canvas.open_file_requested.connect(self.open_single_frame_dialog)
        self.canvas.open_folder_requested.connect(self.open_folder_dialog)
        self.canvas.zoom_changed.connect(self._on_zoom_changed)

        # Timeline
        self.timeline.scrub_requested.connect(self._on_user_scrub)
        self.timeline.range_edited.connect(self._playback.set_range)

        # Playback engine
        self._playback.frame_changed.connect(self._on_frame_changed)
        self._playback.playback_state_changed.connect(self._on_playback_state_changed)
        self._playback.range_changed.connect(self._on_range_changed)
        self._playback.fps_changed.connect(self._on_fps_changed)
        self._playback.actual_fps_updated.connect(self._on_actual_fps_updated)

        # Frame cache
        self._cache.frame_ready.connect(self._on_cache_frame_ready)
        self._cache.cache_updated.connect(self._on_cache_updated)

        # Audio controller
        self._audio.track_loaded.connect(self._on_audio_track_loaded)
        self._audio.load_failed.connect(lambda err: QMessageBox.warning(self, "音频加载失败", err))

        # Inspector
        self.inspector.sequence_selected.connect(self._select_sequence_by_index)
        self.inspector.gap_fill_toggled.connect(self._on_gap_fill_toggled)
        self.inspector.fps_changed.connect(self._playback.set_fps)
        self.inspector.speed_changed.connect(self._playback.set_speed)
        self.inspector.play_mode_changed.connect(self._playback.set_play_mode)
        self.inspector.reverse_toggled.connect(self._playback.set_reverse)
        self.inspector.loop_in_out_toggled.connect(self._playback.set_loop_in_out)

        self.inspector.bg_mode_changed.connect(
            lambda mode, color: self.canvas.set_bg_mode(mode, color if isinstance(color, QColor) else None)
        )
        self.inspector.channel_mode_changed.connect(self.canvas.set_channel_mode)
        self.inspector.pixel_art_toggled.connect(self.canvas.set_pixel_art_mode)
        self.inspector.onion_changed.connect(self._on_onion_changed)
        self.inspector.flip_h_toggled.connect(self.canvas.set_flip_h)
        self.inspector.flip_v_toggled.connect(self.canvas.set_flip_v)
        self.inspector.guides_toggled.connect(self.canvas.set_show_guides)

        self.inspector.import_audio_requested.connect(self.open_audio_dialog)
        self.inspector.clear_audio_requested.connect(self._audio.clear_audio)
        self.inspector.audio_volume_changed.connect(self._audio.set_volume)
        self.inspector.audio_mute_toggled.connect(self._audio.set_muted)
        self.inspector.audio_sync_mode_changed.connect(self._on_audio_settings_changed)
        self.inspector.audio_offset_changed.connect(self._on_audio_offset_changed)
        self.inspector.audio_loop_toggled.connect(self._audio.set_audio_loop)

        self.inspector.range_spin_changed.connect(self._playback.set_range)
        self.inspector.set_in_current_requested.connect(self._playback.set_in_point_to_current)
        self.inspector.set_out_current_requested.connect(self._playback.set_out_point_to_current)
        self.inspector.reset_range_requested.connect(self._playback.reset_range)
        self.inspector.export_requested.connect(self.trigger_export)

    def _setup_shortcuts(self) -> None:
        QShortcut(QKeySequence(Qt.Key.Key_Space), self, self._playback.toggle_play)
        QShortcut(QKeySequence(Qt.Key.Key_Left), self, lambda: self._playback.step(-1))
        QShortcut(QKeySequence(Qt.Key.Key_Right), self, lambda: self._playback.step(1))
        QShortcut(QKeySequence("Shift+Left"), self, lambda: self._playback.step(-10))
        QShortcut(QKeySequence("Shift+Right"), self, lambda: self._playback.step(10))
        QShortcut(QKeySequence(Qt.Key.Key_Comma), self, lambda: self._playback.step(-1))
        QShortcut(QKeySequence(Qt.Key.Key_Period), self, lambda: self._playback.step(1))
        QShortcut(QKeySequence(Qt.Key.Key_Home), self, lambda: self._playback.seek(self._playback.in_index))
        QShortcut(QKeySequence(Qt.Key.Key_End), self, lambda: self._playback.seek(self._playback.out_index))
        QShortcut(QKeySequence("I"), self, self._playback.set_in_point_to_current)
        QShortcut(QKeySequence("O"), self, self._playback.set_out_point_to_current)
        QShortcut(QKeySequence("R"), self, self._playback.reset_range)
        QShortcut(QKeySequence("F"), self, self.canvas.fit_to_window)
        QShortcut(QKeySequence("1"), self, self.canvas.reset_actual_size)
        QShortcut(QKeySequence("B"), self, self._cycle_canvas_bg)
        QShortcut(QKeySequence("H"), self, lambda: self.inspector.flip_h_btn.toggle())

    # --- File Loading ---
    def open_single_frame_dialog(self) -> None:
        exts = " ".join(f"*{e}" for e in sorted(SUPPORTED_IMAGE_EXTS))
        start_dir = str(self._active_sequence.directory) if self._active_sequence else ""
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "选择任意一张序列帧（将自动识别整个序列）",
            start_dir,
            f"图像序列 ({exts});;所有文件 (*)",
        )
        if file_path:
            self.load_from_paths([Path(file_path)])

    def open_folder_dialog(self) -> None:
        start_dir = str(self._active_sequence.directory) if self._active_sequence else ""
        folder = QFileDialog.getExistingDirectory(self, "选择序列帧所在文件夹", start_dir)
        if folder:
            self.load_from_paths([Path(folder)])

    def open_audio_dialog(self) -> None:
        exts = " ".join(f"*{e}" for e in sorted(SUPPORTED_AUDIO_EXTS))
        start_dir = str(self._active_sequence.directory) if self._active_sequence else ""
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "选择音频文件",
            start_dir,
            f"音频文件 ({exts});;所有文件 (*)",
        )
        if file_path:
            self._audio.load_audio(Path(file_path))

    def load_from_paths(self, paths: list[Path]) -> None:
        selected_seq, all_seqs, audio_path = detect_from_dropped_paths(paths)
        if audio_path is not None:
            self._audio.load_audio(audio_path)

        if selected_seq is not None and all_seqs:
            self._all_sequences = all_seqs
            idx = next(
                (i for i, s in enumerate(all_seqs) if s.pattern_name == selected_seq.pattern_name),
                0,
            )
            self._apply_active_sequence(idx)
            self._remember_recent(selected_seq.frames[0].path if selected_seq.frames else selected_seq.directory)
        elif audio_path is None:
            QMessageBox.information(self, "未检测到序列帧", "所选路径中未找到支持的图像序列或音频文件。")

    @property
    def _active_sequence(self) -> Optional[SequenceInfo]:
        if 0 <= self._active_seq_idx < len(self._all_sequences):
            return self._all_sequences[self._active_seq_idx]
        return None

    def _select_sequence_by_index(self, idx: int) -> None:
        if 0 <= idx < len(self._all_sequences) and idx != self._active_seq_idx:
            self._apply_active_sequence(idx)

    def _apply_active_sequence(self, idx: int) -> None:
        self._active_seq_idx = idx
        seq = self._all_sequences[idx]
        self._active_frames = seq.build_gap_filled_frames() if self._gap_fill_enabled else list(seq.frames)

        self._cache.set_frames(self._active_frames)
        self._playback.set_frame_count(len(self._active_frames), reset_range=True)

        self.inspector.set_sequences(self._all_sequences, idx)
        self.inspector.set_range_limits(
            len(self._active_frames),
            self._playback.in_index,
            self._playback.out_index,
        )
        self.tb_export_btn.setEnabled(len(self._active_frames) > 0)

        placeholders = {f.index for f in self._active_frames if f.is_placeholder}
        self.timeline.set_sequence_state(
            len(self._active_frames),
            self._playback.in_index,
            self._playback.out_index,
            self._playback.current_index,
            placeholder_indices=placeholders,
        )
        self._refresh_timeline_audio()
        self.setWindowTitle(f"{seq.pattern_name} — 序列帧播放器")

        # Immediately decode first frame synchronously so canvas appears instantaneously
        if self._active_frames:
            first_img = self._cache.get_frame(0, sync_fallback=True)
            self.canvas.set_frame_image(first_img)
            self.canvas.fit_to_window()
            self._cache.prefetch_around(
                0,
                direction=1,
                ahead=32,
                behind=4,
                range_start=self._playback.in_index,
                range_end=self._playback.out_index,
            )
            self._render_current_frame(0)

    def _on_gap_fill_toggled(self, enabled: bool) -> None:
        self._gap_fill_enabled = enabled
        if self._active_seq_idx >= 0:
            self._apply_active_sequence(self._active_seq_idx)

    # --- Playback & Rendering ---
    def _on_user_scrub(self, idx: int) -> None:
        self._playback.pause()
        self._playback.seek(idx)
        self._audio.sync_to_playback(
            idx,
            self._playback.fps,
            self._playback.in_index,
            is_playing=False,
            force_seek=True,
        )

    def _on_frame_changed(self, idx: int) -> None:
        self.timeline.set_current_index(idx)
        self._render_current_frame(idx)

        r_start, r_end = self._playback.active_range
        self._cache.prefetch_around(
            idx,
            direction=self._playback.current_direction,
            ahead=28,
            behind=4,
            range_start=r_start,
            range_end=r_end,
        )

        self._audio.sync_to_playback(
            idx,
            self._playback.fps,
            self._playback.in_index,
            is_playing=self._playback.is_playing,
            speed=self._playback.speed,
            reverse=self._playback.reverse,
        )

    def _render_current_frame(self, idx: int) -> None:
        if not (0 <= idx < len(self._active_frames)):
            self.canvas.set_frame_image(None)
            self._update_timecode(0)
            return

        img = self._cache.get_frame(idx, sync_fallback=not self._playback.is_playing)
        onion_prev = []
        onion_next = []
        if self._onion_enabled:
            for offset in range(1, self._onion_count + 1):
                if idx - offset >= 0:
                    p_img = self._cache.get_frame(idx - offset, sync_fallback=not self._playback.is_playing)
                    if p_img is not None:
                        onion_prev.append(p_img)
                if idx + offset < len(self._active_frames):
                    n_img = self._cache.get_frame(idx + offset, sync_fallback=not self._playback.is_playing)
                    if n_img is not None:
                        onion_next.append(n_img)

        if img is not None:
            self.canvas.set_frame_image(img, onion_prev=onion_prev, onion_next=onion_next)

        frame_item = self._active_frames[idx]
        seq = self._active_sequence
        res_txt = f"{seq.width}×{seq.height}" if seq and seq.width > 0 else ""
        fps_txt = (
            f"{self._playback.fps:g} FPS (实测 {self._actual_fps:.1f})"
            if self._playback.is_playing and self._actual_fps > 0
            else f"{self._playback.fps:g} FPS"
        )
        gap_tag = " [缺帧补齐]" if frame_item.is_placeholder else ""
        self.canvas.set_hud_lines(
            [
                f"{frame_item.path.name}{gap_tag}",
                f"帧 {idx + 1}/{len(self._active_frames)} (帧号 #{frame_item.frame_number}) · {res_txt}",
                f"{fps_txt} · 缩放 {int(round(self.canvas.zoom * 100))}%",
            ]
        )
        self._update_timecode(idx)

    def _on_cache_frame_ready(self, idx: int) -> None:
        if idx == self._playback.current_index:
            self._render_current_frame(idx)

    def _on_cache_updated(self) -> None:
        self.timeline.set_cached_indices(self._cache.cached_indices())
        self._update_status_bar()

    def _on_playback_state_changed(self, playing: bool) -> None:
        self.btn_play.setText("❚❚ 暂停" if playing else "▶ 播放")
        self._audio.sync_to_playback(
            self._playback.current_index,
            self._playback.fps,
            self._playback.in_index,
            is_playing=playing,
            speed=self._playback.speed,
            reverse=self._playback.reverse,
            force_seek=True,
        )

    def _on_range_changed(self, in_idx: int, out_idx: int) -> None:
        self.timeline.set_range(in_idx, out_idx)
        self.inspector.set_range_limits(len(self._active_frames), in_idx, out_idx)
        self._refresh_timeline_audio()

    def _on_fps_changed(self, fps: float) -> None:
        self.inspector.set_fps_value(fps, emit=False)
        self._refresh_timeline_audio()
        self._update_timecode(self._playback.current_index)

    def _on_actual_fps_updated(self, actual: float) -> None:
        self._actual_fps = actual
        if self._active_frames:
            self._render_current_frame(self._playback.current_index)

    def _on_zoom_changed(self, zoom: float) -> None:
        self.zoom_label.setText(f"缩放 {int(round(zoom * 100))}%")

    def _on_onion_changed(self, enabled: bool, count: int) -> None:
        self._onion_enabled = enabled
        self._onion_count = count
        self.canvas.set_onion_enabled(enabled)
        if self._active_frames:
            self._render_current_frame(self._playback.current_index)

    def _cycle_canvas_bg(self) -> None:
        mode = self.canvas.cycle_bg_mode()
        self.inspector.sync_bg_combo_to_mode(mode)

    # --- Audio Handlers ---
    def _on_audio_track_loaded(self, track: Optional[AudioTrackInfo]) -> None:
        self.inspector.set_audio_track(track)
        self._refresh_timeline_audio()
        self._update_status_bar()

    def _on_audio_settings_changed(self, mode: str) -> None:
        self._audio.set_sync_mode(mode)
        self._refresh_timeline_audio()

    def _on_audio_offset_changed(self, offset_sec: float) -> None:
        self._audio.set_offset_sec(offset_sec)
        self._refresh_timeline_audio()

    def _refresh_timeline_audio(self) -> None:
        self.timeline.set_audio_display(
            self._audio.track,
            self._playback.fps,
            self._audio.sync_mode,
            self._audio.offset_sec,
        )

    # --- Export & Utilities ---
    def trigger_export(self) -> None:
        if not self._active_frames or self._active_sequence is None:
            return
        self._playback.pause()

        if not find_ffmpeg():
            QMessageBox.critical(
                self,
                "未找到 FFmpeg",
                "视频导出依赖 FFmpeg，但当前未在系统路径或 Homebrew 目录中找到 ffmpeg。\n"
                "请在终端运行 `brew install ffmpeg` 后重试。",
            )
            return

        opts = self.inspector.get_export_options()
        fmt_id = str(opts["format_id"])
        ext = str(FORMAT_SPECS[fmt_id]["ext"])
        seq = self._active_sequence
        stem_base = seq.prefix.rstrip("_-.") or "sequence_export"
        in_1 = self._playback.in_index + 1
        out_1 = self._playback.out_index + 1
        default_name = f"{stem_base}_f{in_1}-{out_1}_{self._playback.fps:g}fps{ext}"
        default_path = str(seq.directory / default_name)

        save_path, _ = QFileDialog.getSaveFileName(
            self,
            "选择导出视频保存路径",
            default_path,
            f"{FORMAT_SPECS[fmt_id]['label']} (*{ext});;所有文件 (*)",
        )
        if not save_path:
            return

        out_path = Path(save_path)
        if out_path.suffix.lower() != ext:
            out_path = out_path.with_suffix(ext)

        config = ExportConfig(
            output_path=out_path,
            frames=self._active_frames,
            in_index=self._playback.in_index,
            out_index=self._playback.out_index,
            fps=self._playback.fps,
            format_id=fmt_id,
            quality_preset=str(opts["quality_preset"]),
            scale_percent=int(opts["scale_percent"]),  # type: ignore[arg-type]
            preserve_alpha=bool(opts["preserve_alpha"]),
            bg_color_hex=str(opts["bg_color_hex"]),
            audio_path=self._audio.track.path if self._audio.track else None,
            audio_sync_mode=str(opts["audio_sync_mode"]),
            audio_offset_sec=float(opts["audio_offset_sec"]),  # type: ignore[arg-type]
            audio_volume=float(opts["audio_volume"]),  # type: ignore[arg-type]
            audio_loop=bool(opts["audio_loop"]),
        )

        dlg = ExportDialog(config, parent=self)
        dlg.start_export()
        dlg.exec()

    def save_current_snapshot(self) -> None:
        img = self.canvas.render_composited_snapshot()
        if img is None or not self._active_frames:
            return
        cur = self._active_frames[self._playback.current_index]
        default_path = str(cur.path.parent / f"{cur.path.stem}_snapshot.png")
        save_path, _ = QFileDialog.getSaveFileName(self, "保存当前帧快照", default_path, "PNG 图像 (*.png)")
        if save_path:
            if img.save(save_path, "PNG"):
                self.statusBar().showMessage(f"快照已保存：{save_path}", 4000)
            else:
                QMessageBox.warning(self, "保存失败", f"无法保存图像到 {save_path}")

    def reveal_current_frame(self) -> None:
        if 0 <= self._playback.current_index < len(self._active_frames):
            reveal_in_file_manager(self._active_frames[self._playback.current_index].path)

    # --- Status & Recent Files ---
    @staticmethod
    def _format_time(sec: float) -> str:
        sec = max(0.0, sec)
        mins = int(sec // 60)
        rem = sec - mins * 60
        return f"{mins:02d}:{rem:05.2f}"

    def _update_timecode(self, idx: int) -> None:
        total = len(self._active_frames)
        if total <= 0:
            self.timecode_label.setText("帧 0 / 0  ·  00:00.00 / 00:00.00")
            return
        fps = max(0.5, self._playback.fps)
        cur_t = self._format_time(idx / fps)
        tot_t = self._format_time(total / fps)
        orig_num = self._active_frames[idx].frame_number
        self.timecode_label.setText(f"帧 {idx + 1} / {total} (#{orig_num})  ·  {cur_t} / {tot_t}")

    def _update_status_bar(self) -> None:
        ff_status = "FFmpeg 就绪" if find_ffmpeg() else "未检测到 FFmpeg"
        mem_mb = self._cache.memory_usage_mb()
        cached_cnt = len(self._cache.cached_indices())
        total = len(self._active_frames)
        audio_txt = f"音频：{self._audio.track.path.name}" if self._audio.track else "无音频"
        self.statusBar().showMessage(
            f"{ff_status}  |  已缓存 {cached_cnt}/{total} 帧 ({mem_mb:.1f} MB)  |  {audio_txt}  |  "
            "快捷键：Space 播放 · ←/→ 逐帧 · I/O 设入出点 · F 自适应 · Cmd+E 导出"
        )

    def _remember_recent(self, path: Path) -> None:
        raw = self._settings.value("recent_paths", [])
        recent = list(raw) if isinstance(raw, list) else []
        s_path = str(path)
        if s_path in recent:
            recent.remove(s_path)
        recent.insert(0, s_path)
        self._settings.setValue("recent_paths", recent[: self.MAX_RECENT])
        self._refresh_recent_menu()

    def _refresh_recent_menu(self) -> None:
        self._recent_menu.clear()
        raw = self._settings.value("recent_paths", [])
        recent = list(raw) if isinstance(raw, list) else []
        if not recent:
            empty = QAction("（暂无记录）", self)
            empty.setEnabled(False)
            self._recent_menu.addAction(empty)
            return
        for item in recent:
            p = Path(str(item))
            act = QAction(f"{p.parent.name}/{p.name}", self)
            act.triggered.connect(lambda _c=False, target=p: self.load_from_paths([target]))
            self._recent_menu.addAction(act)
