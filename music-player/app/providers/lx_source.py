"""JS 音源（洛雪 / LX Music 格式）：粘一个脚本地址就能用。

和"JSON 描述音源"的区别：JSON 那套只能描述「一个搜索接口 + 字段映射」，
而 LX 脚本是**代码**，里面可以写多源回退、加解密、签名、歌词格式转换。
这里用内置 QuickJS 把它跑起来（见 app/core/lx_runtime.py）。

配置文件 `data/lx_sources/<id>.json`：

    {
      "id": "feichangdao",
      "name": "非常刀（聚合）",
      "url": "https://raw.githubusercontent.com/.../latest.js",   # 原始地址，用于更新
      "platform": "kw",            # 默认用哪个平台搜索
      "quality": "320k",
      "script": "<脚本全文，离线可用>"
    }

脚本原文存在 JSON 里，是因为这类地址（GitHub raw）在国内常常直连不上，
添加时走镜像拉到本地缓存，之后断网也能加载，需要更新时再点一次「更新脚本」。
"""
from __future__ import annotations

import json
import re
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import requests

from .base import BaseProvider, Track

# GitHub raw 在国内基本直连不通，按顺序试镜像
_MIRROR_PREFIX = (
    "https://ghproxy.net/",
    "https://gh-proxy.com/",
    "https://raw.gitmirror.com/",
    "https://raw.kkgithub.com/",
)
_RAW_HOST = "raw.githubusercontent.com"
_JS_HINTS = ("globalThis.lx", "EVENT_NAMES", "lx.request", "musicUrl")


class LxFetchError(RuntimeError):
    pass


def mirror_candidates(url: str) -> List[str]:
    """给一个脚本地址，列出「直连 + 各镜像」的候选地址。"""
    url = (url or "").strip()
    if not url:
        return []
    out = [url]
    if _RAW_HOST in url:
        tail = url.split(_RAW_HOST, 1)[1].lstrip("/")
        for prefix in _MIRROR_PREFIX:
            out.append(prefix + url)
        # 顺手把 raw 地址换成 jsDelivr 的等价写法
        parts = tail.split("/")
        if len(parts) >= 4:
            owner, repo, branch = parts[0], parts[1], parts[2]
            rest = "/".join(parts[3:])
            out.append(f"https://cdn.jsdelivr.net/gh/{owner}/{repo}@{branch}/{rest}")
    return out


def fetch_script(url: str, timeout: float = 12.0) -> Tuple[str, str]:
    """拉脚本，返回 (脚本内容, 实际成功的地址)。直连失败会依次试镜像。"""
    candidates = mirror_candidates(url)
    if not candidates:
        raise LxFetchError("脚本地址为空")

    errors: List[str] = []
    for cand in candidates:
        try:
            resp = requests.get(cand, timeout=timeout)
            if resp.status_code != 200:
                errors.append(f"{cand} → HTTP {resp.status_code}")
                continue
            text = resp.text
            if len(text) < 80 or not any(h in text for h in _JS_HINTS):
                errors.append(f"{cand} → 返回的不是 LX 脚本")
                continue
            return text, cand
        except Exception as exc:
            errors.append(f"{cand} → {type(exc).__name__}")
    raise LxFetchError("下载失败：\n" + "\n".join(errors[:6]))


def parse_duration(value: Any) -> int:
    """把 '03:45' / 225000(ms) / 225(s) 都换算成秒。"""
    if isinstance(value, (int, float)) and value:
        v = float(value)
        return int(v / 1000) if v > 1000 else int(v)
    text = str(value or "").strip()
    if not text:
        return 0
    if re.fullmatch(r"\d+(\.\d+)?", text):
        v = float(text)
        return int(v / 1000) if v > 1000 else int(v)
    parts = text.split(":")
    try:
        nums = [float(p) for p in parts]
    except ValueError:
        return 0
    seconds = 0.0
    for n in nums:
        seconds = seconds * 60 + n
    return int(seconds)


class LxProvider(BaseProvider):
    """一个 LX 脚本包出来的音源。"""

    version = "1.0.0"

    def __init__(self, ctx=None, spec: Optional[dict] = None):
        super().__init__(ctx)
        self.spec = dict(spec or {})
        self.id = str(self.spec.get("id") or "lx")
        self.name = str(self.spec.get("name") or self.id)
        self.description = "JS 脚本音源（洛雪格式）"
        self.supports = ("search", "stream")

        from app.core.lx_runtime import LxScriptSource  # 缺依赖时由调用方捕获

        script = self.spec.get("script") or ""
        if not script.strip():
            raise RuntimeError("脚本内容为空，请重新下载")
        self.runtime = LxScriptSource(script, self.name)
        self.platforms: Dict[str, dict] = {
            k: v for k, v in self.runtime.sources.items() if isinstance(v, dict)
        }
        self._cache: Dict[str, Tuple[float, str]] = {}
        self._lock = threading.Lock()

    # ---------- 配置 ----------
    def search_platforms(self) -> List[str]:
        """脚本里有 search 动作的平台。"""
        return [k for k, v in self.platforms.items()
                if "search" in (v.get("actions") or [])]

    def platform_label(self, key: str) -> str:
        return str((self.platforms.get(key) or {}).get("name") or key)

    def current_platform(self) -> str:
        want = str(self.spec.get("platform") or "").strip()
        usable = self.search_platforms()
        if want and want in usable:
            return want
        return usable[0] if usable else ""

    def quality(self) -> str:
        return str(self.spec.get("quality") or "320k")

    # ---------- 搜索 ----------
    def search(self, keyword: str, page: int = 1, limit: int = 30) -> List[Track]:
        if page > 1:  # LX 的搜索动作没有分页参数，第 2 页起不再重复返回
            return []
        plat = self.current_platform()
        if not plat:
            raise RuntimeError("这个脚本没有提供搜索能力的平台")
        raw = self.runtime.call("search", plat, {
            "keyword": keyword, "page": page, "limit": limit,
        })
        items = raw if isinstance(raw, list) else []
        tracks: List[Track] = []
        quality = self.quality()
        for it in items[: max(1, limit)]:
            if not isinstance(it, dict):
                continue
            meta = it.get("meta") or {}
            cover = meta.get("picture") or meta.get("picUrl") or it.get("img") or ""
            tracks.append(Track(
                id=f"{self.id}:{plat}:{it.get('id') or it.get('name')}",
                title=str(it.get("name") or it.get("title") or "未知歌曲"),
                artist=str(it.get("singer") or it.get("artist") or ""),
                album=str(it.get("albumName") or it.get("album") or ""),
                duration=parse_duration(it.get("interval") or it.get("duration")),
                provider_id=self.id,
                cover=str(cover),
                extra={"raw": it, "platform": plat, "quality": quality},
            ))
        return tracks

    # ---------- 直链 ----------
    def resolve(self, track: Track, quality: str = "") -> str:
        raw = (track.extra or {}).get("raw")
        plat = (track.extra or {}).get("platform") or self.current_platform()
        if not raw or not plat:
            raise RuntimeError("缺少原始歌曲信息，请重新搜索")

        q = quality or self.quality()
        info = {"type": q, "musicInfo": raw}
        key = f"{plat}|{raw.get('id')}|{raw.get('name')}|{q}"
        with self._lock:
            hit = self._cache.get(key)
            if hit and time.time() - hit[0] < 900:
                return hit[1]

        result = self.runtime.call("musicUrl", plat, info, timeout=40)
        url = ""
        headers: Dict[str, str] = {}
        if isinstance(result, str):
            url = result
        elif isinstance(result, dict):
            url = str(result.get("url") or "")
            headers = dict(result.get("headers") or {})
        if not url:
            raise RuntimeError("脚本没有返回播放地址")

        # 这类聚合接口经常给出「能拿到但已经失效」的地址（403/410，多半是版权限制），
        # 不探测的话 Qt 只会回一句 Could not open file，用户看不出原因。
        ok, reason = self._probe(url, headers)
        if not ok:
            raise RuntimeError(f"拿到的直链不可用（{reason}），这首可能受版权限制，换一首或换平台")

        if headers:
            track.extra["headers"] = headers
        with self._lock:
            self._cache[key] = (time.time(), url)
        return url

    def _probe(self, url: str, headers: Dict[str, str]) -> Tuple[bool, str]:
        """只取 1 个字节探一下，比整首下载便宜得多。"""
        if not url.lower().startswith(("http://", "https://")):
            return True, ""
        try:
            resp = requests.get(url, headers={**headers, "Range": "bytes=0-1"},
                                timeout=8, stream=True, allow_redirects=True)
            status = resp.status_code
            ctype = (resp.headers.get("content-type") or "").lower()
            resp.close()
        except Exception as exc:
            return False, f"{type(exc).__name__}"
        if status in (200, 206) and "html" not in ctype:
            return True, ""
        return False, f"HTTP {status}"

    # ---------- 歌词 ----------
    def lyric(self, track: Track) -> Optional[str]:
        plat = (track.extra or {}).get("platform") or self.current_platform()
        meta = self.platforms.get(plat) or {}
        if "lyric" not in (meta.get("actions") or []):
            return None
        try:
            res = self.runtime.call("lyric", plat, {"musicInfo": (track.extra or {}).get("raw")})
        except Exception:
            return None
        if isinstance(res, dict):
            return res.get("lyric") or None
        return res if isinstance(res, str) else None

    # ---------- 更新 ----------
    def refresh_script(self) -> str:
        url = str(self.spec.get("url") or "")
        if not url:
            raise LxFetchError("没有记录脚本地址，无法更新")
        text, used = fetch_script(url)
        from app.core.lx_runtime import LxScriptSource

        runtime = LxScriptSource(text, self.name)  # 先验证，跑不起来就不落盘
        self.spec["script"] = text
        self.spec["fetched_from"] = used
        self.runtime = runtime
        self.platforms = {k: v for k, v in runtime.sources.items() if isinstance(v, dict)}
        return used


# ---------- 目录读写 ----------
def save_lx_spec(folder: Path, spec: dict, old_id: str = "") -> Path:
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    pid = str(spec.get("id") or "").strip()
    if not pid:
        raise ValueError("id 不能为空")
    if old_id and old_id != pid:
        old = folder / f"{old_id}.json"
        if old.exists():
            old.unlink()
    path = folder / f"{pid}.json"
    path.write_text(json.dumps(spec, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def load_lx_dir(ctx, folder: Path) -> Tuple[Dict[str, LxProvider], Dict[str, Path],
                                           List[Tuple[str, str]]]:
    providers: Dict[str, LxProvider] = {}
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
            if spec.get("enabled", True) is False:
                continue
            provider = LxProvider(ctx, spec)
            providers[provider.id] = provider
            sources[provider.id] = path
        except Exception as exc:
            errors.append((path.name, f"{type(exc).__name__}: {exc}"))
    return providers, sources, errors


def make_id(name: str, url: str) -> str:
    """从名字或地址里凑一个能当文件名用的 id。

    中文名字没法直接当文件名，就退到地址里有意义的那一段
    （例如 .../feichangdao/latest.js → lx_feichangdao）。
    """
    base = re.sub(r"[^0-9A-Za-z_\-]+", "_", (name or "").strip()).strip("_").lower()
    if base:
        return base[:32]
    parts = [p for p in (url or "").split("?")[0].split("/") if p]
    for seg in reversed(parts[:-1] if len(parts) > 1 else parts):
        seg = seg.rsplit(".", 1)[0]
        if seg and not re.fullmatch(r"(main|master|latest|raw|releases?)", seg, re.I):
            cleaned = re.sub(r"[^0-9A-Za-z_\-]+", "_", seg).strip("_").lower()
            if cleaned:
                return f"lx_{cleaned}"[:32]
    return "lx_source"
