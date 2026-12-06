"""本地曲库：SQLite 索引 + 后台扫描线程。"""
from __future__ import annotations

import os
import sqlite3
import threading
import time
from pathlib import Path

from PySide6.QtCore import QThread, Signal

from .metadata import extract_cover, is_audio, read_tags

SCHEMA = """
CREATE TABLE IF NOT EXISTS tracks (
    id       INTEGER PRIMARY KEY AUTOINCREMENT,
    path     TEXT UNIQUE NOT NULL,
    title    TEXT,
    artist   TEXT,
    album    TEXT,
    duration INTEGER DEFAULT 0,
    cover    TEXT DEFAULT '',
    sig      TEXT DEFAULT '',
    added    REAL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_tracks_title  ON tracks(title);
CREATE INDEX IF NOT EXISTS idx_tracks_artist ON tracks(artist);
"""


class Library:
    def __init__(self, db_path: Path | str, cover_dir: Path | str):
        self.db_path = Path(db_path)
        self.cover_dir = Path(cover_dir)
        self.cover_dir.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        try:
            self._conn.execute("PRAGMA journal_mode=WAL")
        except Exception:
            pass
        with self._lock:
            self._conn.executescript(SCHEMA)
            self._conn.commit()

    # ---------- 写入 ----------
    def upsert(self, path: Path) -> bool:
        """新增或更新一首歌，返回是否为新歌。"""
        try:
            st = path.stat()
        except OSError:
            return False
        sig = f"{st.st_size}-{int(st.st_mtime)}"
        key = str(path)
        with self._lock:
            row = self._conn.execute(
                "SELECT id, sig FROM tracks WHERE path = ?", (key,)
            ).fetchone()
            if row and row["sig"] == sig:
                return False

        info = read_tags(path)
        cover = extract_cover(path, self.cover_dir)

        with self._lock:
            if row:
                self._conn.execute(
                    "UPDATE tracks SET title=?, artist=?, album=?, duration=?, cover=?, sig=? "
                    "WHERE id=?",
                    (info["title"], info["artist"], info["album"],
                     info["duration"], cover, sig, row["id"]),
                )
            else:
                self._conn.execute(
                    "INSERT OR IGNORE INTO tracks(path,title,artist,album,duration,cover,sig,added) "
                    "VALUES (?,?,?,?,?,?,?,?)",
                    (key, info["title"], info["artist"], info["album"],
                     info["duration"], cover, sig, time.time()),
                )
            self._conn.commit()
        return row is None

    # ---------- 读取 ----------
    def search(self, keyword: str = "", limit: int = 500) -> list[sqlite3.Row]:
        kw = (keyword or "").strip()
        with self._lock:
            if kw:
                like = f"%{kw}%"
                cur = self._conn.execute(
                    "SELECT * FROM tracks WHERE title LIKE ? OR artist LIKE ? OR album LIKE ? "
                    "ORDER BY artist, title LIMIT ?",
                    (like, like, like, limit),
                )
            else:
                cur = self._conn.execute(
                    "SELECT * FROM tracks ORDER BY artist, title LIMIT ?", (limit,)
                )
            return cur.fetchall()

    def get(self, track_id: int):
        with self._lock:
            return self._conn.execute(
                "SELECT * FROM tracks WHERE id = ?", (track_id,)
            ).fetchone()

    def count(self) -> int:
        with self._lock:
            return self._conn.execute("SELECT COUNT(*) FROM tracks").fetchone()[0]

    def prune(self) -> int:
        """清理已被删除的文件记录。"""
        with self._lock:
            rows = self._conn.execute("SELECT id, path FROM tracks").fetchall()
            gone = [r["id"] for r in rows if not Path(r["path"]).exists()]
            for tid in gone:
                self._conn.execute("DELETE FROM tracks WHERE id = ?", (tid,))
            self._conn.commit()
        return len(gone)

    def close(self) -> None:
        with self._lock:
            self._conn.close()


def collect_audio(folders: list[str]) -> list[Path]:
    found: list[Path] = []
    skip_dirs = {".venv", "node_modules", "__pycache__", "$RECYCLE.BIN", "System Volume Information"}
    for folder in folders:
        root = Path(folder)
        if not root.exists():
            continue
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in dirnames if d not in skip_dirs and not d.startswith(".")]
            for name in filenames:
                p = Path(dirpath) / name
                if is_audio(p):
                    found.append(p)
    return found


class ScanWorker(QThread):
    """后台扫描音乐目录，边扫边入库。"""

    progress = Signal(int, int, str)   # 当前, 总数, 文件名
    done = Signal(int, int)            # 新增, 总数

    def __init__(self, library: Library, folders: list[str], parent=None):
        super().__init__(parent)
        self.library = library
        self.folders = list(folders)

    def run(self) -> None:
        files = collect_audio(self.folders)
        total = len(files)
        added = 0
        for i, path in enumerate(files):
            try:
                if self.library.upsert(path):
                    added += 1
            except Exception:
                pass
            if total and (i % 15 == 0 or i == total - 1):
                self.progress.emit(i + 1, total, path.name)
        self.done.emit(added, total)
