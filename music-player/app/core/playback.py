"""播放引擎：QMediaPlayer 封装 + 播放队列 + 循环/随机模式。

在线音源的播放地址往往是懒解析的（搜索时不返回直链），
所以这里用线程池异步 resolve，避免卡住界面。
"""
from __future__ import annotations

import random
from pathlib import Path
from typing import Callable, List, Optional

from PySide6.QtCore import QObject, QRunnable, QThreadPool, QUrl, Signal
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer

from ..providers.base import Track

MODES = ("list_loop", "single_loop", "shuffle")
MODE_LABEL = {"list_loop": "列表循环", "single_loop": "单曲循环", "shuffle": "随机播放"}
STATE_LABEL = {"playing": "播放中", "paused": "已暂停", "stopped": "已停止", "loading": "解析中"}


class _ResolveSignals(QObject):
    ok = Signal(object, str)
    fail = Signal(object, str)


class _ResolveTask(QRunnable):
    def __init__(self, fn: Callable[[Track], str], track: Track, sig: _ResolveSignals):
        super().__init__()
        self._fn = fn
        self._track = track
        self._sig = sig

    def run(self) -> None:
        try:
            url = self._fn(self._track) or ""
            if url:
                self._sig.ok.emit(self._track, url)
            else:
                self._sig.fail.emit(self._track, "音源没有返回可播放地址")
        except Exception as exc:
            # 音源主动抛的 RuntimeError 已经是人话，不必再带上类名
            detail = str(exc) if isinstance(exc, RuntimeError) else f"{type(exc).__name__}: {exc}"
            self._sig.fail.emit(self._track, detail)


class Playback(QObject):
    track_changed = Signal(object)
    cover_ready = Signal(object)          # 解析直链时顺带取回的封面（播放条单独刷新）
    state_changed = Signal(str)
    position_changed = Signal(int)
    duration_changed = Signal(int)
    mode_changed = Signal(str)
    queue_changed = Signal()
    error = Signal(str)

    def __init__(self, resolver: Optional[Callable[[Track], str]] = None,
                 volume: float = 0.65, parent=None):
        super().__init__(parent)
        self.queue: List[Track] = []
        self.index = -1
        self.mode = "list_loop"
        self._resolver = resolver
        self._pool = QThreadPool.globalInstance()
        self._sig = _ResolveSignals(self)
        self._sig.ok.connect(self._on_resolved)
        self._sig.fail.connect(self._on_resolve_failed)

        self._player = QMediaPlayer(self)
        self._audio = QAudioOutput(self)
        self._audio.setVolume(max(0.0, min(1.0, volume)))
        self._player.setAudioOutput(self._audio)
        self._player.positionChanged.connect(self.position_changed.emit)
        self._player.durationChanged.connect(self.duration_changed.emit)
        self._player.playbackStateChanged.connect(self._on_playback_state)
        self._player.mediaStatusChanged.connect(self._on_media_status)
        self._player.errorOccurred.connect(self._on_error)

    # ---------- 队列 ----------
    def set_queue(self, tracks: List[Track], start: int = 0) -> None:
        self.queue = list(tracks)
        self.queue_changed.emit()
        if self.queue:
            self.play_at(max(0, min(start, len(self.queue) - 1)))

    @property
    def current(self) -> Optional[Track]:
        if 0 <= self.index < len(self.queue):
            return self.queue[self.index]
        return None

    def play_at(self, index: int) -> None:
        if not self.queue:
            return
        self.index = max(0, min(index, len(self.queue) - 1))
        track = self.queue[self.index]
        self.track_changed.emit(track)
        self._start(track)

    def play_track(self, track: Track) -> None:
        """单曲播放（不进入队列）。"""
        self.queue = [track]
        self.index = 0
        self.queue_changed.emit()
        self.track_changed.emit(track)
        self._start(track)

    # ---------- 播放控制 ----------
    def _url_of(self, track: Track) -> str:
        url = track.url or track.extra.get("path") or ""
        if url.startswith(("http://", "https://")):
            return url
        if url and Path(url).exists():
            return url
        return ""

    def _start(self, track: Track) -> None:
        url = self._url_of(track)
        if url:
            self._load(url)
            return
        if not self._resolver:
            self.error.emit("当前音源无法播放该曲目")
            return
        self.state_changed.emit("loading")
        self._pool.start(_ResolveTask(self._resolver, track, self._sig))

    def _load(self, url: str) -> None:
        if url.startswith(("http://", "https://")):
            self._player.setSource(QUrl(url))
        else:
            self._player.setSource(QUrl.fromLocalFile(url))
        self._player.play()

    def _on_resolved(self, track: Track, url: str) -> None:
        if self.current is not track:
            return
        self._load(url)
        if track.cover:
            self.cover_ready.emit(track)

    def _on_resolve_failed(self, track: Track, message: str) -> None:
        if self.current is not track:
            return
        self.state_changed.emit("stopped")
        self.error.emit(f"无法播放《{track.title}》：{message}")

    def toggle(self) -> None:
        state = self._player.playbackState()
        if state == QMediaPlayer.PlaybackState.PlayingState:
            self._player.pause()
        elif state == QMediaPlayer.PlaybackState.PausedState:
            self._player.play()
        else:
            if self.current:
                self.play_at(self.index)
            elif self.queue:
                self.play_at(0)

    def stop(self) -> None:
        self._player.stop()

    def seek(self, ms: int) -> None:
        self._player.setPosition(max(0, ms))

    def position(self) -> int:
        return self._player.position()

    def duration(self) -> int:
        return self._player.duration()

    def set_volume(self, value: float) -> None:
        self._audio.setVolume(max(0.0, min(1.0, value)))

    def next(self, auto: bool = False) -> None:
        if not self.queue:
            return
        if self.mode == "shuffle" and len(self.queue) > 1:
            target = self.index
            while target == self.index:
                target = random.randrange(len(self.queue))
        else:
            target = self.index + 1
        if target >= len(self.queue):
            target = 0
        self.play_at(target)

    def prev(self) -> None:
        if not self.queue:
            return
        if self._player.position() > 3000:
            self._player.setPosition(0)
            return
        target = self.index - 1
        if target < 0:
            target = len(self.queue) - 1
        self.play_at(target)

    def cycle_mode(self) -> str:
        i = MODES.index(self.mode) if self.mode in MODES else 0
        self.mode = MODES[(i + 1) % len(MODES)]
        self.mode_changed.emit(self.mode)
        return self.mode

    def set_mode(self, mode: str) -> None:
        if mode in MODES:
            self.mode = mode
            self.mode_changed.emit(mode)

    # ---------- 事件 ----------
    def _on_playback_state(self, state) -> None:
        if state == QMediaPlayer.PlaybackState.PlayingState:
            self.state_changed.emit("playing")
        elif state == QMediaPlayer.PlaybackState.PausedState:
            self.state_changed.emit("paused")
        else:
            self.state_changed.emit("stopped")

    def _on_media_status(self, status) -> None:
        if status == QMediaPlayer.MediaStatus.EndOfMedia:
            if self.mode == "single_loop":
                self._player.setPosition(0)
                self._player.play()
            else:
                self.next(auto=True)

    def _on_error(self, err, message: str) -> None:
        if err != QMediaPlayer.Error.NoError:
            self.state_changed.emit("stopped")
            self.error.emit(f"播放失败：{message or '未知错误'}")
