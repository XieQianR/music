"""音源插件基类。

任何放在 providers 目录（内置或 data/plugins）下的 .py 文件，
只要暴露下面二选一，就会被自动注册成一个音源：

    def create(ctx) -> BaseProvider
    PROVIDER = 某个 BaseProvider 实例

ctx 里带着 config / library / cover_dir，够用了。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple


@dataclass
class Track:
    id: str
    title: str
    artist: str = ""
    album: str = ""
    duration: int = 0                 # 秒
    provider_id: str = "local"
    url: str = ""                     # 可直接播放/下载的地址；本地音源是文件路径
    cover: str = ""
    extra: Dict[str, Any] = field(default_factory=dict)

    @property
    def is_remote(self) -> bool:
        return self.url.startswith(("http://", "https://"))


class BaseProvider:
    """所有音源的共同接口。子类至少要实现 search()。"""

    id: str = "base"
    name: str = "未命名音源"
    version: str = "0.0.0"
    author: str = ""
    description: str = ""
    supports: Tuple[str, ...] = ("search",)

    def __init__(self, ctx=None):
        self.ctx = ctx

    # --- 必须实现 ---
    def search(self, keyword: str, page: int = 1, limit: int = 30) -> List[Track]:
        """关键字搜索。page 从 1 开始。"""
        return []

    # --- 按需实现 ---
    def resolve(self, track: Track, quality: str = "320k") -> str:
        """把搜索结果解析成可播放 URL。返回空串表示失败。"""
        return track.url

    def lyric(self, track: Track) -> Optional[str]:
        """返回 LRC 文本，没有就返回 None。"""
        return None

    def headers(self, track: Track) -> Dict[str, str]:
        """下载/播放该曲目时附带的请求头（Referer、Cookie 等）。"""
        return dict(track.extra.get("headers") or {})
