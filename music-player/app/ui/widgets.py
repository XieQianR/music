"""自定义控件：图标按钮、封面、播放条、歌词面板。"""
from __future__ import annotations

import re
from pathlib import Path
from typing import List, Optional, Tuple

from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QListWidget, QPushButton, QSlider, QVBoxLayout, QWidget,
)

from ..providers.base import Track
from . import icons
from .models import fmt_duration
from .theme import SUB, TEXT

_LRC_TAG = re.compile(r"\[(\d{1,2}):(\d{1,2})(?:[.:](\d{1,3}))?\]")


# ---------------- 通用控件 ----------------
class IconButton(QPushButton):
    def __init__(self, name: str, tooltip: str = "", size: int = 18,
                 color: str = TEXT, checkable: bool = False, parent=None):
        super().__init__(parent)
        self.setObjectName("IconButton")
        self._name = name
        self._size = size
        self._color = color
        self.setIcon(icons.icon(name, color, size))
        self.setIconSize(QSize(size, size))
        self.setFixedSize(size + 14, size + 14)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setCheckable(checkable)
        if tooltip:
            self.setToolTip(tooltip)

    def set_icon(self, name: str, color: Optional[str] = None, size: Optional[int] = None) -> None:
        self._name = name
        self._color = color or self._color
        self._size = size or self._size
        self.setIcon(icons.icon(self._name, self._color, self._size))
        self.setIconSize(QSize(self._size, self._size))


class SeekSlider(QSlider):
    """点击槽位直接跳转的滑块。"""

    seek_clicked = Signal(int)

    def __init__(self, parent=None):
        super().__init__(Qt.Orientation.Horizontal, parent)
        self.setRange(0, 0)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self.maximum() > 0:
            ratio = event.position().x() / max(1, self.width())
            self.setValue(int(self.maximum() * min(1.0, max(0.0, ratio))))
            self.seek_clicked.emit(self.value())
        super().mousePressEvent(event)


class CoverLabel(QLabel):
    def __init__(self, size: int = 56, radius: int = 8, parent=None):
        super().__init__(parent)
        self._size = size
        self._radius = radius
        self.setFixedSize(size, size)
        self.setPixmap(icons.placeholder_cover(size))

    def set_image(self, path: str) -> None:
        if path and Path(path).exists():
            pm = QPixmap(path)
            if not pm.isNull():
                self.setPixmap(_rounded(pm, self._size, self._radius))
                return
        self.setPixmap(icons.placeholder_cover(self._size))


def _rounded(pm: QPixmap, size: int, radius: float) -> QPixmap:
    scaled = pm.scaled(size, size, Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                       Qt.TransformationMode.SmoothTransformation)
    if scaled.width() > size or scaled.height() > size:
        scaled = scaled.copy((scaled.width() - size) // 2, (scaled.height() - size) // 2, size, size)
    out = QPixmap(size, size)
    out.fill(Qt.GlobalColor.transparent)
    painter = QPainter(out)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    path = QPainterPath()
    path.addRoundedRect(QRectF(0, 0, size, size), radius, radius)
    painter.setClipPath(path)
    painter.drawPixmap(0, 0, scaled)
    painter.end()
    return out


class NavButton(QPushButton):
    def __init__(self, text: str, icon_name: str, parent=None):
        super().__init__("  " + text, parent)
        self.setObjectName("NavButton")
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(38)
        self._icon_name = icon_name
        self.setIcon(icons.icon(icon_name, SUB, 16))
        self.setIconSize(QSize(16, 16))

    def set_active(self, active: bool) -> None:
        self.setChecked(active)
        self.setIcon(icons.icon(self._icon_name, TEXT if active else SUB, 16))


# ---------------- 播放条 ----------------
class PlayerBar(QFrame):
    play_clicked = Signal()
    prev_clicked = Signal()
    next_clicked = Signal()
    mode_clicked = Signal()
    lyric_clicked = Signal()
    seek_requested = Signal(int)
    volume_changed = Signal(float)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("PlayerBar")
        self.setFixedHeight(94)
        self._seeking = False

        root = QHBoxLayout(self)
        root.setContentsMargins(18, 10, 18, 10)
        root.setSpacing(14)

        self.cover = CoverLabel(56, 8)
        root.addWidget(self.cover)

        info = QVBoxLayout()
        info.setSpacing(2)
        self.title = QLabel("未在播放")
        self.title.setObjectName("TrackTitle")
        self.artist = QLabel("从列表里选一首歌开始")
        self.artist.setObjectName("TrackArtist")
        info.addStretch(1)
        info.addWidget(self.title)
        info.addWidget(self.artist)
        info.addStretch(1)
        holder = QWidget()
        holder.setLayout(info)
        holder.setFixedWidth(186)
        root.addWidget(holder)

        self.prev_btn = IconButton("prev", "上一首", 16)
        self.play_btn = IconButton("play", "播放 / 暂停", 20, "#FFFFFF")
        self.play_btn.setObjectName("PlayButton")
        self.play_btn.setFixedSize(42, 42)
        self.play_btn.setIconSize(QSize(18, 18))
        self.next_btn = IconButton("next", "下一首", 16)
        controls = QHBoxLayout()
        controls.setSpacing(8)
        controls.addWidget(self.prev_btn)
        controls.addWidget(self.play_btn)
        controls.addWidget(self.next_btn)
        ctrl_box = QWidget()
        ctrl_box.setLayout(controls)
        root.addWidget(ctrl_box)

        progress = QHBoxLayout()
        progress.setSpacing(8)
        self.pos_label = QLabel("00:00")
        self.pos_label.setObjectName("TimeLabel")
        self.pos_label.setFixedWidth(36)
        self.pos_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.dur_label = QLabel("00:00")
        self.dur_label.setObjectName("TimeLabel")
        self.dur_label.setFixedWidth(36)
        self.progress = SeekSlider()
        progress.addWidget(self.pos_label)
        progress.addWidget(self.progress, 1)
        progress.addWidget(self.dur_label)
        prog_box = QWidget()
        prog_box.setLayout(progress)
        root.addWidget(prog_box, 1)

        self.vol_btn = IconButton("volume", "静音", 16)
        self.volume = SeekSlider()
        self.volume.setRange(0, 100)
        self.volume.setValue(65)
        self.volume.setFixedWidth(76)
        self.mode_btn = IconButton("loop", "列表循环", 16)
        self.lyric_btn = IconButton("lyric", "歌词", 16, checkable=True)
        root.addWidget(self.vol_btn)
        root.addWidget(self.volume)
        root.addWidget(self.mode_btn)
        root.addWidget(self.lyric_btn)

        # 内部联动
        self.prev_btn.clicked.connect(self.prev_clicked.emit)
        self.next_btn.clicked.connect(self.next_clicked.emit)
        self.play_btn.clicked.connect(self.play_clicked.emit)
        self.mode_btn.clicked.connect(self.mode_clicked.emit)
        self.lyric_btn.clicked.connect(self.lyric_clicked.emit)
        self.progress.sliderPressed.connect(self._on_seek_start)
        self.progress.sliderReleased.connect(self._on_seek_end)
        self.progress.seek_clicked.connect(self._on_seek_click)
        self.volume.valueChanged.connect(lambda v: self.volume_changed.emit(v / 100.0))

    # ---------- 外部调用 ----------
    def set_track(self, track: Optional[Track]) -> None:
        if track is None:
            self.title.setText("未在播放")
            self.artist.setText("从列表里选一首歌开始")
            self.cover.set_image("")
            return
        title = track.title
        if len(title) > 22:
            title = title[:21] + "…"
        self.title.setText(title)
        self.artist.setText(track.artist or "未知歌手")
        self.cover.set_image(track.cover or "")

    def set_state(self, state: str) -> None:
        if state == "playing":
            self.play_btn.set_icon("pause", "#FFFFFF", 18)
        else:
            self.play_btn.set_icon("play", "#FFFFFF", 18)

    def set_position(self, ms: int) -> None:
        if self._seeking:
            return
        self.progress.setValue(max(0, ms))
        self.pos_label.setText(fmt_duration(ms // 1000).replace("--:--", "00:00"))

    def set_duration(self, ms: int) -> None:
        self.progress.setMaximum(max(0, ms))
        self.dur_label.setText(fmt_duration(ms // 1000).replace("--:--", "00:00"))

    def set_mode(self, mode: str) -> None:
        mapping = {
            "list_loop": ("loop", "列表循环"),
            "single_loop": ("loop_single", "单曲循环"),
            "shuffle": ("shuffle", "随机播放"),
        }
        name, tip = mapping.get(mode, mapping["list_loop"])
        self.mode_btn.set_icon(name)
        self.mode_btn.setToolTip(tip)

    def set_muted(self, muted: bool) -> None:
        self.vol_btn.set_icon("mute" if muted else "volume")

    # ---------- 内部 ----------
    def _on_seek_start(self) -> None:
        self._seeking = True

    def _on_seek_end(self) -> None:
        self._seeking = False
        self.seek_requested.emit(self.progress.value())

    def _on_seek_click(self, value: int) -> None:
        self._seeking = False
        self.seek_requested.emit(value)


# ---------------- 歌词 ----------------
def parse_lrc(text: str) -> List[Tuple[int, str]]:
    lines: List[Tuple[int, str]] = []
    if not text:
        return lines
    for raw in text.splitlines():
        stamps = _LRC_TAG.findall(raw)
        if not stamps:
            continue
        content = _LRC_TAG.sub("", raw).strip()
        for minute, second, frac in stamps:
            ms = int(minute) * 60000 + int(second) * 1000
            if frac:
                ms += int(frac.ljust(3, "0")[:3])
            lines.append((ms, content))
    lines.sort(key=lambda x: x[0])
    return lines


class LyricPanel(QFrame):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("LyricPane")
        self.setFixedWidth(286)
        self._times: List[int] = []
        self._current = -1

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(10)
        header = QLabel("歌词")
        header.setObjectName("LyricTitle")
        layout.addWidget(header)

        self.list = QListWidget()
        self.list.setObjectName("LyricList")
        self.list.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.setWordWrap(True)
        self.list.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        layout.addWidget(self.list, 1)

    def clear(self, tip: str = "暂无歌词") -> None:
        self.list.clear()
        self._times.clear()
        self._current = -1
        self.list.addItem(tip)

    def set_lyrics(self, text: Optional[str]) -> None:
        self.list.clear()
        self._times.clear()
        self._current = -1
        parsed = parse_lrc(text or "")
        if not parsed:
            self.clear()
            return
        for _, content in parsed:
            self.list.addItem(content or "♪")
        self._times = [t for t, _ in parsed]
        self.list.setCurrentRow(0)

    def sync(self, ms: int) -> None:
        if not self._times:
            return
        idx = 0
        for i, t in enumerate(self._times):
            if t <= ms:
                idx = i
            else:
                break
        if idx != self._current:
            self._current = idx
            self.list.setCurrentRow(idx)
            self.list.scrollToItem(self.list.item(idx))
