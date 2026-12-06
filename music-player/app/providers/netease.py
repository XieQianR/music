"""内置音源：网易云音乐（官方免费外链）。

搜索走公开的 web 接口，播放和下载走官方免费外链：

    https://music.163.com/song/media/outer/url?id=<歌曲ID>.mp3

非付费曲目会 302 跳到 CDN，直接给到 128k 的 mp3；
VIP / 付费专辑 / 已下架曲目会被重定向到 `/404` 页面，这里会识别出来并给出明确提示，
不做任何绕过（不碰登录态、不碰加密参数）。

所以这个音源的能力边界是「版权方允许免费试听/下载的那部分」，
搜索结果里能搜到的付费曲目会照常显示，但点播放会提示拿不到外链。
"""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Dict, List, Optional

import requests

from .base import BaseProvider, Track

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
)
HEADERS = {
    "User-Agent": UA,
    "Referer": "https://music.163.com/",
    "Cookie": "appver=2.0.2; os=pc",
}

SEARCH_API = "https://music.163.com/api/search/get/web"
DETAIL_API = "https://music.163.com/api/song/detail"
LYRIC_API = "https://music.163.com/api/song/lyric"
OUTER_API = "https://music.163.com/song/media/outer/url?id={sid}.mp3"

# fee 字段：0/8 免费可听，1 VIP，4 付费专辑
FEE_HINT = {1: "VIP 专享", 4: "付费专辑"}
CACHE_TTL = 900          # 直链缓存 15 分钟，CDN 地址本身带时效签名
MIN_AUDIO_BYTES = 100_000


class NeteaseProvider(BaseProvider):
    id = "netease"
    name = "网易云音乐"
    version = "1.0.0"
    author = "builtin"
    description = "公开接口搜索，官方免费外链播放/下载；VIP 与无版权曲目取不到地址。"
    supports = ("search", "stream", "download", "lyric")

    # ---------- 搜索 ----------
    def search(self, keyword: str, page: int = 1, limit: int = 30) -> List[Track]:
        kw = (keyword or "").strip()
        if not kw:
            return []
        params = {
            "s": kw,
            "type": 1,                       # 1 = 单曲
            "limit": limit,
            "offset": max(0, (page - 1) * limit),
            "total": "true",
        }
        resp = requests.get(SEARCH_API, params=params, headers=HEADERS, timeout=15)
        resp.raise_for_status()
        payload = resp.json() or {}
        songs = (payload.get("result") or {}).get("songs") or []
        if not isinstance(songs, list):
            return []

        tracks = [self._to_track(item) for item in songs if item.get("id")]
        self._fill_details(tracks)
        return tracks

    def _to_track(self, item: dict) -> Track:
        artists = " / ".join(
            str(a.get("name")) for a in (item.get("artists") or []) if a.get("name")
        )
        album = (item.get("album") or {}).get("name") or ""
        raw_id = item.get("id")
        try:
            song_id: object = int(raw_id)
        except (TypeError, ValueError):
            song_id = raw_id
        return Track(
            id=str(raw_id),
            title=str(item.get("name") or "未命名").strip(),
            artist=artists or "未知歌手",
            album=str(album),
            duration=int((item.get("duration") or 0) / 1000),
            provider_id=self.id,
            url="",                          # 懒解析：播放/下载时才换直链
            extra={
                "song_id": song_id,
                "fee": item.get("fee", 0),
                "headers": dict(HEADERS),
            },
        )

    def _fill_details(self, tracks: List[Track]) -> None:
        """一次批量详情请求补上封面和精确时长；失败就当没这一步。"""
        ids = [t.extra["song_id"] for t in tracks][:50]
        if not ids:
            return
        try:
            resp = requests.get(
                DETAIL_API,
                params={"ids": json.dumps(ids, separators=(",", ":"))},
                headers=HEADERS,
                timeout=15,
            )
            resp.raise_for_status()
            detail = {str(s.get("id")): s for s in (resp.json().get("songs") or [])}
        except Exception:
            return
        for track in tracks:
            item = detail.get(track.id)
            if not item:
                continue
            pic = ((item.get("album") or {}).get("picUrl")) or ""
            if pic:
                track.extra["pic"] = pic
            if item.get("duration"):
                track.duration = int(item["duration"] / 1000)

    # ---------- 解析直链 ----------
    def resolve(self, track: Track, quality: str = "320k") -> str:
        cached = track.extra.get("resolved")
        if isinstance(cached, tuple) and cached and time.time() - cached[1] < CACHE_TTL:
            return cached[0]

        sid = track.extra.get("song_id") or track.id
        url = OUTER_API.format(sid=sid)
        try:
            with requests.get(
                url, headers=HEADERS, timeout=20, stream=True, allow_redirects=True
            ) as resp:
                resp.raise_for_status()
                final = resp.url or url
                ctype = (resp.headers.get("Content-Type") or "").lower()
                length = int(resp.headers.get("Content-Length") or 0)
        except requests.RequestException as exc:
            raise RuntimeError(f"获取播放地址失败：{exc}") from exc

        # 不可用曲目会被重定向到 /404 的 HTML 页面
        if "/404" in final or "audio" not in ctype or (0 < length < MIN_AUDIO_BYTES):
            fee = track.extra.get("fee", 0)
            reason = FEE_HINT.get(fee) or "可能已下架或无版权"
            # 标题由播放器拼，这里只说原因
            raise RuntimeError(f"没有免费外链（{reason}）")

        track.extra["resolved"] = (final, time.time())
        self._cache_cover(track)
        return final

    # ---------- 封面 ----------
    def _cache_cover(self, track: Track) -> None:
        """把封面落到本地缓存，播放条才能显示（控件只认本地文件）。"""
        pic = track.extra.get("pic")
        cover_dir = getattr(self.ctx, "cover_dir", None) if self.ctx else None
        if not pic or cover_dir is None:
            return
        try:
            target = Path(cover_dir) / f"ne_{track.extra.get('song_id') or track.id}.img"
            if target.exists() and target.stat().st_size > 1024:
                track.cover = str(target)
                return
            resp = requests.get(pic, headers={"User-Agent": UA}, timeout=12)
            if resp.ok and len(resp.content) > 1024:
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(resp.content)
                track.cover = str(target)
        except Exception:
            pass

    # ---------- 歌词 ----------
    def lyric(self, track: Track) -> Optional[str]:
        sid = track.extra.get("song_id") or track.id
        try:
            resp = requests.get(
                LYRIC_API,
                params={"id": sid, "lv": 1, "kv": 1, "tv": -1},
                headers=HEADERS,
                timeout=15,
            )
            resp.raise_for_status()
            data = resp.json() or {}
            text = (data.get("lrc") or {}).get("lyric") or ""
            return text.strip() or None
        except Exception:
            return None

    def headers(self, track: Track) -> Dict[str, str]:
        return dict(track.extra.get("headers") or HEADERS)


def create(ctx):
    return NeteaseProvider(ctx)
