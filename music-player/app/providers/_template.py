"""音源插件模板。

用法：
1. 复制本文件到 data/plugins/ 下，改个文件名（例如 mysource.py）；
2. 改 id / name / version，实现 search 和 resolve；
3. 主程序「设置 → 重新加载插件」即可生效。

注意：文件名以 _ 开头的不会被加载，所以这份模板放在 providers 里是安全的。
"""
from __future__ import annotations

from typing import List

import requests

from app.providers.base import BaseProvider, Track


class MyProvider(BaseProvider):
    id = "mysource"              # 全局唯一，更新时会按这个 id 比对
    name = "我的音源"
    version = "1.0.0"
    author = "you"
    description = "示例：替换成你自己的接口"
    supports = ("search", "stream", "download")

    def search(self, keyword: str, page: int = 1, limit: int = 30) -> List[Track]:
        # 1) 请求接口
        # resp = requests.get(
        #     "https://example.com/api/search",
        #     params={"kw": keyword, "page": page, "size": limit},
        #     headers={"User-Agent": "Mozilla/5.0", "Referer": "https://example.com/"},
        #     timeout=12,
        # )
        # data = resp.json()
        #
        # 2) 把每条结果映射成 Track
        tracks: List[Track] = []
        # for item in data.get("data", []):
        #     tracks.append(Track(
        #         id=str(item["id"]),
        #         title=item["name"],
        #         artist=item["singer"],
        #         album=item.get("album", ""),
        #         duration=int(item.get("duration", 0)),
        #         provider_id=self.id,
        #         extra={"raw": item},          # 原样存着，resolve 时要用
        #     ))
        return tracks

    def resolve(self, track: Track, quality: str = "320k") -> str:
        """把 Track 解析成可直接播放/下载的 URL。"""
        # 有些接口搜索时就带播放地址：
        raw = track.extra.get("raw") or {}
        # return raw.get("url", "")
        return ""

    def lyric(self, track: Track):
        """可选：返回 LRC 文本。"""
        return None

    def headers(self, track: Track) -> dict:
        """可选：播放/下载时附带的请求头，很多音源必须有 Referer 才能 200。"""
        return {"User-Agent": "Mozilla/5.0"}


def create(ctx):
    return MyProvider(ctx)
