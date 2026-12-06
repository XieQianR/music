"""内置「本地音乐」音源：把曲库当成一个可搜索、可播放的音源。"""
from __future__ import annotations

from typing import List

from .base import BaseProvider, Track


class LocalProvider(BaseProvider):
    id = "local"
    name = "本地音乐"
    version = "1.0.0"
    author = "builtin"
    description = "扫描本地文件夹建立曲库，按标题/歌手/专辑搜索，直接本地播放。"
    supports = ("search", "stream")

    @property
    def library(self):
        return getattr(self.ctx, "library", None)

    def search(self, keyword: str = "", page: int = 1, limit: int = 500) -> List[Track]:
        lib = self.library
        if lib is None:
            return []
        out: List[Track] = []
        for row in lib.search(keyword, limit):
            out.append(
                Track(
                    id=str(row["id"]),
                    title=row["title"] or "",
                    artist=row["artist"] or "",
                    album=row["album"] or "",
                    duration=row["duration"] or 0,
                    provider_id="local",
                    url=row["path"],
                    cover=row["cover"] or "",
                    extra={"path": row["path"]},
                )
            )
        return out

    def resolve(self, track: Track, quality: str = "320k") -> str:
        return track.extra.get("path") or track.url


def create(ctx):
    return LocalProvider(ctx)
