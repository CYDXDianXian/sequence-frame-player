"""Audio playback synchronization (QMediaPlayer) and FFmpeg waveform extraction."""

from __future__ import annotations

import json
import struct
import subprocess
from pathlib import Path
from typing import Optional

from PySide6.QtCore import QObject, QThread, QUrl, Signal
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer

from app.core.models import AudioTrackInfo
from app.utils.paths import find_ffmpeg, find_ffprobe


class _AudioAnalyzerWorker(QThread):
    """Background worker that probes audio metadata and extracts normalized waveform peaks."""

    finished_ok = Signal(object)  # AudioTrackInfo
    failed = Signal(str)

    def __init__(self, audio_path: Path, num_bins: int = 800, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self._audio_path = audio_path
        self._num_bins = num_bins

    def run(self) -> None:
        try:
            info = AudioTrackInfo(path=self._audio_path)
            ffprobe = find_ffprobe()
            if ffprobe:
                proc = subprocess.run(
                    [
                        ffprobe,
                        "-v",
                        "error",
                        "-select_streams",
                        "a:0",
                        "-show_entries",
                        "stream=codec_name,sample_rate,channels,duration:format=duration",
                        "-of",
                        "json",
                        str(self._audio_path),
                    ],
                    capture_output=True,
                    text=True,
                    timeout=15,
                )
                if proc.returncode == 0 and proc.stdout.strip():
                    data = json.loads(proc.stdout)
                    streams = data.get("streams") or []
                    fmt = data.get("format") or {}
                    if streams:
                        st = streams[0]
                        info.codec_name = str(st.get("codec_name", ""))
                        if st.get("sample_rate"):
                            info.sample_rate = int(st["sample_rate"])
                        if st.get("channels"):
                            info.channels = int(st["channels"])
                    dur_raw = (streams[0].get("duration") if streams else None) or fmt.get("duration")
                    if dur_raw is not None:
                        info.duration_sec = float(dur_raw)

            # Extract low-rate mono s16le PCM to compute lightweight visual peaks
            ffmpeg = find_ffmpeg()
            if ffmpeg:
                pcm_proc = subprocess.run(
                    [
                        ffmpeg,
                        "-v",
                        "error",
                        "-i",
                        str(self._audio_path),
                        "-vn",
                        "-ac",
                        "1",
                        "-ar",
                        "1000",
                        "-f",
                        "s16le",
                        "pipe:1",
                    ],
                    capture_output=True,
                    timeout=20,
                )
                if pcm_proc.returncode == 0 and pcm_proc.stdout:
                    raw = pcm_proc.stdout
                    sample_count = len(raw) // 2
                    if sample_count > 0:
                        if info.duration_sec <= 0:
                            info.duration_sec = sample_count / 1000.0
                        samples = struct.unpack(f"<{sample_count}h", raw[: sample_count * 2])
                        bins = min(self._num_bins, sample_count)
                        chunk = max(1, sample_count // bins)
                        peaks: list[float] = []
                        max_val = 1.0
                        for i in range(0, sample_count, chunk):
                            segment = samples[i : i + chunk]
                            peak = max(abs(s) for s in segment) / 32768.0
                            peaks.append(peak)
                            if peak > max_val:
                                max_val = peak
                        # Normalize peaks gently while preserving quiet passages
                        scale = 1.0 / max(max_val, 0.15)
                        info.peaks = [min(1.0, p * scale) for p in peaks[: self._num_bins]]

            self.finished_ok.emit(info)
        except Exception as exc:
            self.failed.emit(str(exc))


class AudioController(QObject):
    """Manages audio file loading, waveform extraction, and synced preview playback."""

    track_loaded = Signal(object)  # AudioTrackInfo | None
    load_failed = Signal(str)

    def __init__(self, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self._track: Optional[AudioTrackInfo] = None
        self._worker: Optional[_AudioAnalyzerWorker] = None

        self._audio_output = QAudioOutput(self)
        self._audio_output.setVolume(0.85)

        self._player = QMediaPlayer(self)
        self._player.setAudioOutput(self._audio_output)

        self._sync_mode: str = "fit_range"  # "fit_range" | "timeline_sync"
        self._offset_sec: float = 0.0
        self._audio_loop: bool = False
        self._muted: bool = False
        self._volume: float = 0.85

    @property
    def track(self) -> Optional[AudioTrackInfo]:
        return self._track

    @property
    def sync_mode(self) -> str:
        return self._sync_mode

    @property
    def offset_sec(self) -> float:
        return self._offset_sec

    @property
    def audio_loop(self) -> bool:
        return self._audio_loop

    @property
    def volume(self) -> float:
        return self._volume

    def load_audio(self, path: Path) -> None:
        self.stop()
        if self._worker and self._worker.isRunning():
            self._worker.quit()
            self._worker.wait(500)

        self._player.setSource(QUrl.fromLocalFile(str(path)))
        self._worker = _AudioAnalyzerWorker(path, parent=self)
        self._worker.finished_ok.connect(self._on_analyzed)
        self._worker.failed.connect(self.load_failed.emit)
        self._worker.start()

    def _on_analyzed(self, info: AudioTrackInfo) -> None:
        self._track = info
        self.track_loaded.emit(info)

    def clear_audio(self) -> None:
        self.stop()
        self._player.setSource(QUrl())
        self._track = None
        self.track_loaded.emit(None)

    def set_sync_mode(self, mode: str) -> None:
        if mode in ("fit_range", "timeline_sync"):
            self._sync_mode = mode

    def set_offset_sec(self, offset_sec: float) -> None:
        self._offset_sec = float(offset_sec)

    def set_audio_loop(self, enabled: bool) -> None:
        self._audio_loop = bool(enabled)

    def set_volume(self, volume: float) -> None:
        self._volume = max(0.0, min(1.0, float(volume)))
        self._audio_output.setVolume(0.0 if self._muted else self._volume)

    def set_muted(self, muted: bool) -> None:
        self._muted = bool(muted)
        self._audio_output.setVolume(0.0 if self._muted else self._volume)

    def stop(self) -> None:
        if self._player.playbackState() != QMediaPlayer.PlaybackState.StoppedState:
            self._player.pause()

    def compute_audio_position_sec(self, frame_index: int, fps: float, in_index: int) -> float:
        if fps <= 0:
            return 0.0
        if self._sync_mode == "fit_range":
            base_sec = (frame_index - in_index) / fps
        else:
            base_sec = frame_index / fps
        return base_sec + self._offset_sec

    def sync_to_playback(
        self,
        frame_index: int,
        fps: float,
        in_index: int,
        is_playing: bool,
        speed: float = 1.0,
        reverse: bool = False,
        force_seek: bool = False,
    ) -> None:
        """Align QMediaPlayer position & state with the sequence playback engine."""
        if self._track is None:
            return

        # Reverse audio playback is not natively supported by QMediaPlayer; pause silently
        if not is_playing or reverse:
            if self._player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
                self._player.pause()
            if force_seek and not reverse:
                target_sec = self.compute_audio_position_sec(frame_index, fps, in_index)
                if target_sec >= 0:
                    self._player.setPosition(int(target_sec * 1000))
            return

        target_sec = self.compute_audio_position_sec(frame_index, fps, in_index)
        dur = self._track.duration_sec

        if target_sec < 0:
            if self._player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
                self._player.pause()
            return

        if dur > 0 and target_sec >= dur:
            if self._audio_loop:
                target_sec = target_sec % dur
            else:
                if self._player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
                    self._player.pause()
                return

        target_ms = int(target_sec * 1000)
        if abs(self._player.playbackRate() - speed) > 0.02:
            self._player.setPlaybackRate(max(0.25, min(4.0, speed)))

        current_ms = self._player.position()
        if force_seek or abs(current_ms - target_ms) > 120:
            self._player.setPosition(target_ms)

        if self._player.playbackState() != QMediaPlayer.PlaybackState.PlayingState:
            self._player.play()
