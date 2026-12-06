"""示例在线音源：Internet Archive 上的公有领域 / CC 授权音频。

选它的原因：不需要任何 API Key、返回直链、内容本身就是合法可传播的。
它同时也是一份「怎么接一个在线音源」的可跑示例——照抄 _template.py 改接口即可。
"""
from __future__ import annotations

import urllib.parse
from typing import List, Optional

import requests

from .base import BaseProvider, Track

SEARCH_API = "https://archive.org/advancedsearch.php"
META_API = "https://archive.org/metadata/"
UA = {"User-Agent": "MusicDesk/1.0 (+personal use)"}


def _to_seconds(text: str) -> int:
    if not text:
        return 0
    parts = [p for p in str(text).split(":") if p.strip().isdigit()]
    total = 0
    for p in parts:
        total = total * 60 + int(p)
    return total


class ArchiveProvider(BaseProvider):
    id = "archive"
    name = "公共版权音源"
    version = "1.0.0"
    author = "builtin"
    description = "Internet Archive 公有领域与 CC 授权录音，可在线播放与下载。"
    supports = ("search", "stream", "download")

    def search(self, keyword: str, page: int = 1, limit: int = 20) -> List[Track]:
        kw = (keyword or "").strip()
        if not kw:
            return []
        params = [
            ("q", f'({kw}) AND mediatype:(audio)'),
            ("fl[]", "identifier"),
            ("fl[]", "title"),
            ("fl[]", "creator"),
            ("fl[]", "runtime"),
            ("rows", str(limit)),
            ("page", str(page)),
            ("output", "json"),
            ("sort[]", "downloads desc"),
        ]
        resp = requests.get(SEARCH_API, params=params, headers=UA, timeout=15)
        resp.raise_for_status()
        docs = (resp.json().get("response") or {}).get("docs") or []

        out: List[Track] = []
        for doc in docs:
            ident = doc.get("identifier") or ""
            if not ident:
                continue
            creator = doc.get("creator")
            if isinstance(creator, list):
                creator = ", ".join(str(c) for c in creator if c)
            out.append(
                Track(
                    id=ident,
                    title=str(doc.get("title") or ident),
                    artist=str(creator or "Internet Archive"),
                    album="Internet Archive",
                    duration=_to_seconds(str(doc.get("runtime") or "")),
                    provider_id=self.id,
                    extra={"identifier": ident},
                )
            )
        return out

    def resolve(self, track: Track, quality: str = "320k") -> str:
        ident = track.extra.get("identifier") or track.id
        resp = requests.get(META_API + urllib.parse.quote(ident), headers=UA, timeout=20)
        resp.raise_for_status()
        files = resp.json().get("files") or []

        prefer = ("VBR MP3", "MP3", "Ogg Vorbis", "Flac")
        pick = None
        for want in prefer:
            for f in files:
                if str(f.get("format", "")).lower() == want.lower() and f.get("name"):
                    pick = f
                    break
            if pick:
                break
        if not pick:
            return ""
        name = urllib.parse.quote(str(pick["name"]))
        return f"https://archive.org/download/{urllib.parse.quote(ident)}/{name}"

    def lyric(self, track: Track) -> Optional[str]:
        return None


def create(ctx):
    return ArchiveProvider(ctx)
