"""音频标签与封面读取（基于 mutagen）。"""
from __future__ import annotations

import hashlib
import re
from pathlib import Path

from mutagen import File as MutagenFile

AUDIO_EXT = {
    ".mp3", ".flac", ".wav", ".m4a", ".aac",
    ".ogg", ".opus", ".wma", ".ape", ".aiff", ".aif",
}

_LEADING_TRACK_NO = re.compile(r"^\s*\d{1,3}\s*[.、_\-]\s*")
_SEPARATORS = (" - ", " – ", " — ", " _ ")


def _split_stem(stem: str) -> tuple[str, str]:
    """从「01. 歌名 - 歌手」这类文件名里猜出标题和歌手。"""
    name = _LEADING_TRACK_NO.sub("", stem).strip()
    for sep in _SEPARATORS:
        if sep in name:
            left, _, right = name.partition(sep)
            if left.strip() and right.strip():
                return left.strip(), right.strip()
    return name or stem, ""


def is_audio(path: Path) -> bool:
    return path.suffix.lower() in AUDIO_EXT


def _first(value) -> str:
    if value is None:
        return ""
    if isinstance(value, (list, tuple)):
        return str(value[0]) if value else ""
    return str(value)


def read_tags(path: Path) -> dict:
    """读取标题/歌手/专辑/时长；标签缺失时从文件名推断。"""
    info = {"title": path.stem, "artist": "", "album": "", "duration": 0}
    guess_title, guess_artist = _split_stem(path.stem)
    try:
        mf = MutagenFile(str(path), easy=True)
    except Exception:
        info["title"] = guess_title
        info["artist"] = guess_artist
        return info
    if mf is None:
        info["title"] = guess_title
        info["artist"] = guess_artist
        return info
    try:
        tag_title = _first(mf.get("title"))
        tag_artist = _first(mf.get("artist"))
        info["title"] = tag_title or guess_title
        info["artist"] = tag_artist or guess_artist
        info["album"] = _first(mf.get("album"))
    except Exception:
        info["title"] = guess_title
        info["artist"] = guess_artist
    try:
        length = getattr(mf.info, "length", None)
        if length:
            info["duration"] = int(length)
    except Exception:
        pass
    return info


def extract_cover(path: Path, cover_dir: Path, key: str | None = None) -> str:
    """把内嵌封面导出成图片文件，返回路径；没有封面返回空串。"""
    raw = b""
    try:
        mf = MutagenFile(str(path))
        if mf is None:
            return ""
        pictures = getattr(mf, "pictures", None)
        if pictures:
            raw = bytes(pictures[0].data)
        elif mf.tags is not None and hasattr(mf.tags, "getall"):
            apics = mf.tags.getall("APIC")
            if apics:
                raw = bytes(apics[0].data)
        elif mf.tags is not None and "covr" in mf.tags:
            raw = bytes(mf.tags["covr"][0])
    except Exception:
        return ""

    if not raw:
        return ""

    digest = key or hashlib.md5(str(path).encode("utf-8")).hexdigest()
    target = cover_dir / f"{digest}.img"
    if not target.exists():
        try:
            target.write_bytes(raw)
        except Exception:
            return ""
    return str(target)


def find_sidecar_lyric(path: Path) -> Path | None:
    """找同名 .lrc 歌词文件。"""
    lrc = path.with_suffix(".lrc")
    if lrc.exists():
        return lrc
    return None
