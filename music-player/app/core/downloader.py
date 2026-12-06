"""下载队列：断点续传 + 标签写入。

只用单线程顺序下载，稳定且不会把带宽打满搞到卡顿。
"""
from __future__ import annotations

import queue
import re
import threading
import time
from pathlib import Path
from typing import Optional

import requests
from PySide6.QtCore import QObject, QThread, Signal

from ..providers.base import Track

_BAD = re.compile(r'[\\/:*?"<>|\r\n\t]')
EXT_OK = (".mp3", ".flac", ".m4a", ".ogg", ".wav", ".opus", ".aac")


def sanitize(name: str, fallback: str = "untitled") -> str:
    cleaned = _BAD.sub("_", name or "").strip().strip(".")
    return cleaned[:80] or fallback


class _Worker(QThread):
    def __init__(self, manager: "DownloadManager"):
        super().__init__()
        self.manager = manager

    def run(self) -> None:
        while True:
            tid = self.manager._queue.get()
            if tid is None:
                break
            self.manager._run(tid)


class DownloadManager(QObject):
    task_added = Signal(int)
    task_updated = Signal(int)
    file_ready = Signal(str)

    def __init__(self, download_dir: str, quality: str = "320k", parent=None):
        super().__init__(parent)
        self.download_dir = Path(download_dir)
        self.download_dir.mkdir(parents=True, exist_ok=True)
        self.quality = quality
        self.tasks: dict[int, dict] = {}
        self._lock = threading.Lock()
        self._next_id = 1
        self._queue: queue.Queue = queue.Queue()
        self._worker = _Worker(self)
        self._worker.start()

    def enqueue(self, track: Track, provider=None) -> int:
        with self._lock:
            tid = self._next_id
            self._next_id += 1

        ext = ".mp3"
        probe = (track.url or track.extra.get("ext") or "").split("?")[0]
        suffix = Path(probe).suffix.lower()
        if suffix in EXT_OK:
            ext = suffix
        name = f"{sanitize(track.artist, '未知歌手')} - {sanitize(track.title, '未命名')}{ext}"

        self.tasks[tid] = {
            "id": tid,
            "title": track.title,
            "artist": track.artist,
            "provider": track.provider_id,
            "status": "排队中",
            "progress": 0.0,
            "received": 0,
            "total": 0,
            "speed": 0.0,
            "target": str(self.download_dir / name),
            "error": "",
            "_track": track,
            "_provider": provider,
        }
        self.task_added.emit(tid)
        self._queue.put(tid)
        return tid

    def _touch(self, tid: int) -> None:
        self.task_updated.emit(tid)

    def _run(self, tid: int) -> None:
        task = self.tasks.get(tid)
        if not task:
            return
        track: Track = task["_track"]
        provider = task["_provider"]
        try:
            url = track.url
            if not (url and url.startswith("http")) and provider is not None:
                task["status"] = "解析地址"
                self._touch(tid)
                url = provider.resolve(track, self.quality) or ""
            if not url:
                raise RuntimeError("音源没有返回可下载地址")

            headers = dict(provider.headers(track)) if provider else {}
            headers.setdefault("User-Agent", "Mozilla/5.0")

            target = Path(task["target"])
            part = target.with_suffix(target.suffix + ".part")
            existing = part.stat().st_size if part.exists() else 0
            if existing:
                headers["Range"] = f"bytes={existing}-"

            task["status"] = "下载中"
            self._touch(tid)

            with requests.get(url, headers=headers, stream=True, timeout=30) as resp:
                resp.raise_for_status()
                length = int(resp.headers.get("Content-Length") or 0)
                if resp.status_code == 206 and existing:
                    total = length + existing
                    mode = "ab"
                else:
                    existing = 0
                    total = length
                    mode = "wb"
                task["total"] = total

                got = existing
                last_t = time.time()
                last_b = got
                with open(part, mode) as fh:
                    for chunk in resp.iter_content(65536):
                        if not chunk:
                            continue
                        fh.write(chunk)
                        got += len(chunk)
                        now = time.time()
                        if now - last_t >= 0.35:
                            task["received"] = got
                            task["progress"] = (got / total * 100.0) if total else 0.0
                            task["speed"] = (got - last_b) / (now - last_t)
                            last_t, last_b = now, got
                            self._touch(tid)

            if part.exists():
                part.replace(target)
            self._write_tags(track, target)
            task["status"] = "已完成"
            task["progress"] = 100.0
            task["speed"] = 0.0
            task["received"] = task["total"] or task["received"]
            self._touch(tid)
            self.file_ready.emit(str(target))
        except Exception as exc:
            task["status"] = "失败"
            task["error"] = f"{type(exc).__name__}: {exc}"
            task["speed"] = 0.0
            self._touch(tid)

    @staticmethod
    def _write_tags(track: Track, path: Path) -> None:
        try:
            from mutagen import File as MutagenFile

            mf = MutagenFile(str(path), easy=True)
            if mf is None:
                return
            if mf.tags is None:
                mf.add_tags()
            mf["title"] = track.title
            if track.artist:
                mf["artist"] = track.artist
            if track.album:
                mf["album"] = track.album
            mf.save()
        except Exception:
            pass

    def shutdown(self) -> None:
        self._queue.put(None)
        self._worker.wait(3000)
