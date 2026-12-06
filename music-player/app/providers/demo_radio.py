"""示例在线音源：网络电台（radio-browser.info）。

这是一个「开箱即用」的示例：不需要 API Key，国内网络也能直连，
返回的是电台的直播流地址，可以直接在线播放。
适合用来验证音源切换 / 在线播放链路。

注意：电台是直播流，没有时长也不适合下载，所以 supports 里没有 download。
"""
from __future__ import annotations

from typing import List

import requests

from .base import BaseProvider, Track

API = "https://de1.api.radio-browser.info/json/stations/search"
UA = {"User-Agent": "MusicDesk/1.0"}


class RadioProvider(BaseProvider):
    id = "radio"
    name = "网络电台"
    version = "1.0.0"
    author = "builtin"
    description = "radio-browser 公共电台目录，按名字搜索全球电台并在线收听。"
    supports = ("search", "stream")

    def search(self, keyword: str, page: int = 1, limit: int = 30) -> List[Track]:
        kw = (keyword or "").strip() or "jazz"
        params = {
            "name": kw,
            "limit": limit,
            "offset": max(0, (page - 1) * limit),
            "hidebroken": "true",
            "order": "clickcount",
            "reverse": "true",
        }
        resp = requests.get(API, params=params, headers=UA, timeout=15)
        resp.raise_for_status()
        data = resp.json()
        if not isinstance(data, list):
            return []

        out: List[Track] = []
        for item in data:
            url = item.get("url_resolved") or item.get("url") or ""
            if not url:
                continue
            country = item.get("country") or ""
            tags = (item.get("tags") or "").split(",")[:2]
            artist = " · ".join([p for p in [country, ", ".join(t.strip() for t in tags if t.strip())] if p])
            out.append(
                Track(
                    id=str(item.get("stationuuid") or url),
                    title=str(item.get("name") or "未命名电台").strip(),
                    artist=artist or "网络电台",
                    album="直播流",
                    duration=0,
                    provider_id=self.id,
                    url=url,
                    cover=item.get("favicon") or "",
                    extra={"codec": item.get("codec", ""), "bitrate": item.get("bitrate", 0)},
                )
            )
        return out

    def resolve(self, track: Track, quality: str = "320k") -> str:
        return track.url

    def headers(self, track: Track) -> dict:
        return {"User-Agent": "Mozilla/5.0"}


def create(ctx):
    return RadioProvider(ctx)
