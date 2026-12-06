"""示例插件：iTunes 搜索（30 秒官方试听片段）。

这是一个**完整可跑**的示例，用来对照着写自己的音源：
搜索走公开的 iTunes Search API，返回官方试听地址（30 秒 m4a），
所以 supports 里没有 download —— 试听片段不适合当成品下载。

文件名以 `_` 开头，所以不会被自动加载。
想真正装进程序跑，用工具复制一份到 data/plugins：

    python tools/new_plugin.py itunes
"""
from __future__ import annotations

from typing import List, Optional

import requests

from app.providers.base import BaseProvider, Track

API = "https://itunes.apple.com/search"


class ITunesPreview(BaseProvider):
    id = "itunes"
    name = "iTunes 试听"
    version = "1.0.0"
    author = "example"
    description = "iTunes 公开搜索接口，播放 30 秒官方试听片段（不可下载）。"
    supports = ("search", "stream")

    def search(self, keyword: str, page: int = 1, limit: int = 30) -> List[Track]:
        kw = (keyword or "").strip()
        if not kw:
            return []
        params = {
            "term": kw,
            "media": "music",
            "entity": "song",
            "limit": min(limit, 200),
            "offset": max(0, (page - 1) * limit),
        }
        resp = requests.get(API, params=params, timeout=15)
        resp.raise_for_status()
        items = (resp.json() or {}).get("results") or []

        tracks: List[Track] = []
        for item in items:
            preview = item.get("previewUrl") or ""
            if not preview:
                continue
            tracks.append(
                Track(
                    id=str(item.get("trackId") or ""),
                    title=str(item.get("trackName") or "未命名").strip(),
                    artist=str(item.get("artistName") or "未知歌手"),
                    album=str(item.get("collectionName") or ""),
                    duration=int((item.get("trackTimeMillis") or 0) / 1000),
                    provider_id=self.id,
                    url=preview,          # 搜索时就有直链，播放/下载直接用
                    extra={
                        "art": item.get("artworkUrl100") or "",
                        "genre": item.get("primaryGenreName") or "",
                    },
                )
            )
        return tracks

    def resolve(self, track: Track, quality: str = "320k") -> str:
        """这里其实用不到（track.url 已经是直链），保留是为了说明接口。"""
        return track.url

    def lyric(self, track: Track) -> Optional[str]:
        return None                  # 这个接口没有歌词


def create(ctx):
    return ITunesPreview(ctx)
