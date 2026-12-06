"""曲目表格模型。"""
from __future__ import annotations

from typing import Dict, List, Optional

from PySide6.QtCore import QAbstractTableModel, QModelIndex, Qt
from PySide6.QtGui import QColor

from ..providers.base import Track
from .theme import SUB


def fmt_duration(seconds) -> str:
    total = int(seconds or 0)
    if total <= 0:
        return "--:--"
    minutes, sec = divmod(total, 60)
    hours, minutes = divmod(minutes, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{sec:02d}"
    return f"{minutes:02d}:{sec:02d}"


class TrackModel(QAbstractTableModel):
    HEADERS = ("#", "标题", "歌手", "专辑", "时长", "音源")

    def __init__(self, tracks: Optional[List[Track]] = None,
                 names: Optional[Dict[str, str]] = None, parent=None):
        super().__init__(parent)
        self._tracks: List[Track] = list(tracks or [])
        self.names: Dict[str, str] = dict(names or {})

    # ---------- Qt 接口 ----------
    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self._tracks)

    def columnCount(self, parent: QModelIndex = QModelIndex()) -> int:
        return len(self.HEADERS)

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if orientation == Qt.Orientation.Horizontal and role == Qt.ItemDataRole.DisplayRole:
            return self.HEADERS[section]
        return None

    def data(self, index: QModelIndex, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid() or index.row() >= len(self._tracks):
            return None
        track = self._tracks[index.row()]
        col = index.column()

        if role == Qt.ItemDataRole.DisplayRole:
            if col == 0:
                return index.row() + 1
            if col == 1:
                return track.title
            if col == 2:
                return track.artist or "—"
            if col == 3:
                return track.album or "—"
            if col == 4:
                return fmt_duration(track.duration) if track.duration > 0 else "—"
            if col == 5:
                return self.names.get(track.provider_id, track.provider_id)
        if role == Qt.ItemDataRole.TextAlignmentRole and col in (0, 4):
            return int(Qt.AlignmentFlag.AlignCenter)
        if role == Qt.ItemDataRole.ForegroundRole and col in (0, 4, 5):
            return QColor(SUB)
        if role == Qt.ItemDataRole.ToolTipRole:
            return track.url or str(track.extra.get("path", ""))
        return None

    # ---------- 业务接口 ----------
    def set_tracks(self, tracks: List[Track]) -> None:
        self.beginResetModel()
        self._tracks = list(tracks)
        self.endResetModel()

    def track_at(self, row: int) -> Optional[Track]:
        if 0 <= row < len(self._tracks):
            return self._tracks[row]
        return None

    def tracks(self) -> List[Track]:
        return list(self._tracks)

    def update_names(self, names: Dict[str, str]) -> None:
        self.names = dict(names)
        if self._tracks:
            self.dataChanged.emit(self.index(0, 5), self.index(len(self._tracks) - 1, 5))
