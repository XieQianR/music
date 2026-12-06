"""自定义音源：用一份 JSON 描述接口，不写代码就能接入一个音源。

文件放在 `data/custom_sources/*.json`，每个文件就是一个音源，例如：

    {
      "id": "mysource",
      "name": "我的音源",
      "version": "1.0.0",
      "supports": ["search", "stream", "download"],
      "headers": {"User-Agent": "Mozilla/5.0", "Referer": "https://example.com/"},
      "search": {
        "url": "https://api.example.com/search?q={kw}&page={page}&limit={limit}",
        "method": "GET",
        "list_path": "data.songs",
        "duration_unit": "ms",
        "map": {
          "id": "id",
          "title": "name",
          "artist": "artists[0].name",
          "album": "album.name",
          "duration": "duration",
          "cover": "album.picUrl",
          "url": ""
        }
      },
      "stream": {"url": "https://api.example.com/play?id={id}"},
      "lyric": {"url": "https://api.example.com/lyric?id={id}", "path": "lrc.lyric"}
    }

字段说明（都可省略）：
  search.url        必填。占位符 {kw} {page} {limit} {offset}；值会做 URL 编码
  search.method     GET（默认）/ POST
  search.body       POST 的数据模板，占位符同上（会被 JSON 转义后填入）
  search.list_path  结果列表的取值路径，支持 a.b[0].c；留空表示返回的 JSON 本身就是列表
  search.map        字段映射，键为 id/title/artist/album/duration/cover/url
                    右侧是该字段在结果项里的路径；url 填了就不走 stream
  search.duration_unit  duration 的单位：s（默认）或 ms
  stream.url        播放地址模板，占位符 {id} {title} {artist} {album}，也可用 {raw.xxx} 取原始字段
  stream.field      另一种写法：直接取搜索结果里的某个字段当作直链
  stream.check      是否在播放前探测地址可用性，默认 true
  lyric.url / path  歌词地址模板 + 歌词文本在返回 JSON 中的路径
  headers           所有请求（搜索 / 解析 / 下载）都会带上的请求头

`resolve()` 会把最终地址缓存 15 分钟，避免每次跳转都重新请求。
"""
from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import quote_plus

import requests

from .base import BaseProvider, Track

DEFAULT_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
)
CACHE_TTL = 900
MIN_AUDIO_BYTES = 20_000

_TOKEN = re.compile(r"\{([^{}]+)\}")


def pick(obj: Any, path: str) -> Any:
    """按 `a.b[0].c` 取值；取不到返回 None。"""
    if obj is None or not path:
        return None
    cur = obj
    for part in str(path).replace("[", ".").replace("]", "").split("."):
        part = part.strip()
        if not part:
            continue
        if isinstance(cur, dict):
            cur = cur.get(part)
        elif isinstance(cur, (list, tuple)):
            try:
                cur = cur[int(part)]
            except (ValueError, IndexError):
                return None
        else:
            return None
        if cur is None:
            return None
    return cur


def fill(template: str, values: dict, raw: Any = None, escape: bool = False) -> str:
    """把 {kw} {page} {raw.xxx} 之类的占位符替换成实际值。"""

    def repl(match: re.Match) -> str:
        key = match.group(1).strip()
        if key.startswith("raw."):
            value = pick(raw, key[4:]) if raw is not None else None
        else:
            value = values.get(key)
        text = "" if value is None else str(value)
        return json.dumps(text)[1:-1] if escape else quote_plus(text)

    return _TOKEN.sub(repl, str(template or ""))


def validate_spec(spec: dict) -> str:
    """校验一份 spec，返回空串表示通过，否则返回问题描述。"""
    if not isinstance(spec, dict):
        return "内容必须是一个 JSON 对象"
    pid = str(spec.get("id") or "").strip()
    if not pid:
        return "缺少 id"
    if not re.fullmatch(r"[A-Za-z0-9_\-]+", pid):
        return "id 只能用字母、数字、下划线或短横线"
    search = spec.get("search") or {}
    if not isinstance(search, dict):
        return "search 必须是对象"
    if not str(search.get("url") or "").strip():
        return "缺少搜索地址 search.url"
    if "{kw}" not in str(search.get("url")) and "{kw}" not in str(search.get("body") or ""):
        return "搜索地址里要有 {kw} 占位符，否则关键字传不进去"
    stream = spec.get("stream") or {}
    if stream and not isinstance(stream, dict):
        return "stream 必须是对象"
    m = search.get("map") or {}
    if m and not isinstance(m, dict):
        return "search.map 必须是对象"
    return ""


class CustomApiProvider(BaseProvider):
    """由 JSON 描述驱动的通用音源。"""

    def __init__(self, ctx=None, spec: Optional[dict] = None):
        super().__init__(ctx)
        spec = spec or {}
        self.spec = spec
        self.id = str(spec.get("id") or "").strip() or "custom"
        self.name = str(spec.get("name") or self.id)
        self.version = str(spec.get("version") or "1.0.0")
        self.author = str(spec.get("author") or "custom")
        self.description = str(spec.get("description") or "自定义音源（JSON 描述）")
        supports = spec.get("supports") or ("search", "stream")
        self.supports = tuple(str(s) for s in supports)
        self.base_headers = dict(spec.get("headers") or {})
        self.base_headers.setdefault("User-Agent", DEFAULT_UA)
        self.search_conf = dict(spec.get("search") or {})
        self.stream_conf = dict(spec.get("stream") or {})
        self.lyric_conf = dict(spec.get("lyric") or {})
        self.mapping = dict(self.search_conf.get("map") or {})

    # ---------- 搜索 ----------
    def search(self, keyword: str, page: int = 1, limit: int = 30) -> List[Track]:
        conf = self.search_conf
        url_tpl = str(conf.get("url") or "").strip()
        if not url_tpl:
            raise RuntimeError("这个自定义音源没有配置搜索地址")
        values = {
            "kw": keyword or "",
            "page": page,
            "limit": limit,
            "offset": max(0, (page - 1) * limit),
        }
        url = fill(url_tpl, values)
        method = str(conf.get("method") or "GET").upper()
        body_tpl = str(conf.get("body") or "")
        body = fill(body_tpl, values, escape=True) if body_tpl else None
        headers = dict(self.base_headers)
        if body and body.lstrip().startswith(("{", "[")):
            headers.setdefault("Content-Type", "application/json")

        try:
            if method == "POST":
                resp = requests.post(url, data=body, headers=headers, timeout=20)
            else:
                resp = requests.get(url, headers=headers, timeout=20)
            resp.raise_for_status()
        except requests.RequestException as exc:
            raise RuntimeError(f"搜索请求失败：{exc}") from exc

        try:
            data = resp.json()
        except ValueError as exc:
            head = (resp.text or "")[:80].replace("\n", " ")
            raise RuntimeError(f"接口返回的不是 JSON（{head}）") from exc

        items = pick(data, conf.get("list_path") or "") if conf.get("list_path") else data
        if items is None:
            raise RuntimeError(f"按 list_path「{conf.get('list_path')}」找不到结果列表")
        if isinstance(items, dict):
            items = list(items.values())
        if not isinstance(items, list):
            raise RuntimeError("list_path 指向的内容不是列表")

        tracks: List[Track] = []
        for item in items[: max(1, int(limit))]:
            track = self._to_track(item)
            if track is not None:
                tracks.append(track)
        return tracks

    def _to_track(self, item: Any) -> Optional[Track]:
        if not isinstance(item, dict):
            return None
        unit = str(self.search_conf.get("duration_unit") or "s").lower()

        def field(key: str):
            path = self.mapping.get(key)
            return pick(item, path) if path else None

        title = field("title")
        if not title:
            return None
        raw_id = field("id")
        if raw_id in (None, ""):
            raw_id = str(title)[:32]

        artist = field("artist")
        if isinstance(artist, (list, tuple)):
            artist = " / ".join(str(a) for a in artist if a)
        elif isinstance(artist, dict):
            artist = str(artist.get("name") or "")

        album = field("album") or ""
        if isinstance(album, dict):
            album = str(album.get("name") or "")

        duration = 0
        raw_duration = field("duration")
        if raw_duration not in (None, ""):
            try:
                duration = int(float(raw_duration))
                if unit == "ms":
                    duration //= 1000
            except (TypeError, ValueError):
                duration = 0

        cover = field("cover") or ""
        if isinstance(cover, dict):
            cover = str(cover.get("url") or "")

        direct = field("url") or ""
        return Track(
            id=str(raw_id),
            title=str(title).strip(),
            artist=str(artist or "未知歌手").strip(),
            album=str(album).strip(),
            duration=max(0, duration),
            provider_id=self.id,
            url=str(direct) if str(direct).startswith(("http://", "https://")) else "",
            cover="",
            extra={
                "raw": item,
                "pic": str(cover) if str(cover).startswith(("http://", "https://")) else "",
                "headers": dict(self.base_headers),
            },
        )

    # ---------- 解析直链 ----------
    def resolve(self, track: Track, quality: str = "320k") -> str:
        cached = track.extra.get("resolved")
        if isinstance(cached, tuple) and len(cached) == 2 and time.time() - cached[1] < CACHE_TTL:
            return cached[0]

        url = ""
        tpl = str(self.stream_conf.get("url") or "").strip()
        field_path = str(self.stream_conf.get("field") or "").strip()
        if tpl:
            url = fill(
                tpl,
                {"id": track.id, "title": track.title, "artist": track.artist,
                 "album": track.album},
                raw=track.extra.get("raw"),
            )
        elif field_path:
            value = pick(track.extra.get("raw"), field_path)
            url = "" if value is None else str(value)
        if not url:
            url = track.url or ""
        if not url:
            raise RuntimeError("没有拿到播放地址（检查 stream.url 或 stream.field）")
        if not url.startswith(("http://", "https://")):
            return url

        if self.stream_conf.get("check", True):
            url = self._probe(track, url)

        track.extra["resolved"] = (url, time.time())
        self._cache_cover(track)
        return url

    def _probe(self, track: Track, url: str) -> str:
        """确认地址真的是音频，而不是登录页 / 404 页。"""
        try:
            with requests.get(
                url, headers=dict(self.base_headers), timeout=20,
                stream=True, allow_redirects=True,
            ) as resp:
                final = resp.url or url
                ctype = (resp.headers.get("Content-Type") or "").lower()
                length = int(resp.headers.get("Content-Length") or 0)
                first = next(resp.iter_content(512), b"") or b""
        except requests.RequestException as exc:
            raise RuntimeError(f"获取播放地址失败：{exc}") from exc

        looks_html = "html" in ctype or first.lstrip()[:4] in (b"<!DO", b"<htm")
        if looks_html:
            raise RuntimeError("返回的是网页不是音频（可能需要登录或接口已失效）")
        if 0 < length < MIN_AUDIO_BYTES:
            raise RuntimeError(f"返回内容太小（{length} 字节），可能不是完整音频")
        return final

    # ---------- 歌词 ----------
    def lyric(self, track: Track) -> Optional[str]:
        url_tpl = str(self.lyric_conf.get("url") or "").strip()
        if not url_tpl:
            return None
        url = fill(
            url_tpl,
            {"id": track.id, "title": track.title, "artist": track.artist},
            raw=track.extra.get("raw"),
        )
        try:
            resp = requests.get(url, headers=dict(self.base_headers), timeout=15)
            resp.raise_for_status()
        except requests.RequestException:
            return None
        path = str(self.lyric_conf.get("path") or "").strip()
        if path:
            try:
                text = pick(resp.json(), path)
            except ValueError:
                return None
            return str(text).strip() or None if text else None
        return (resp.text or "").strip() or None

    # ---------- 封面 ----------
    def _cache_cover(self, track: Track) -> None:
        pic = track.extra.get("pic")
        cover_dir = getattr(self.ctx, "cover_dir", None) if self.ctx else None
        if not pic or cover_dir is None:
            return
        try:
            suffix = Path(str(pic).split("?")[0]).suffix or ".img"
            target = Path(cover_dir) / f"cs_{self.id}_{track.id}{suffix}"
            if target.exists() and target.stat().st_size > 1024:
                track.cover = str(target)
                return
            resp = requests.get(pic, headers={"User-Agent": self.base_headers["User-Agent"]},
                                timeout=12)
            if resp.ok and len(resp.content) > 1024:
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(resp.content)
                track.cover = str(target)
        except Exception:
            pass

    def headers(self, track: Track) -> Dict[str, str]:
        return dict(track.extra.get("headers") or self.base_headers)


def load_from_dir(ctx, folder: Path) -> Tuple[Dict[str, "CustomApiProvider"], Dict[str, Path],
                                              List[Tuple[str, str]]]:
    """扫描 data/custom_sources/*.json，返回 (音源, 来源文件, 错误)。"""
    providers: Dict[str, CustomApiProvider] = {}
    sources: Dict[str, Path] = {}
    errors: List[Tuple[str, str]] = []
    folder = Path(folder)
    if not folder.exists():
        return providers, sources, errors

    for path in sorted(folder.glob("*.json")):
        if path.name.startswith(("_", ".")):
            continue
        try:
            spec = json.loads(path.read_text(encoding="utf-8"))
            problem = validate_spec(spec)
            if problem:
                raise RuntimeError(problem)
            if spec.get("enabled", True) is False:
                continue
            provider = CustomApiProvider(ctx, spec)
            providers[provider.id] = provider
            sources[provider.id] = path
        except Exception as exc:
            errors.append((path.name, f"{type(exc).__name__}: {exc}"))
    return providers, sources, errors
