"""命令行调试音源插件：不开界面就能验证 search / resolve / lyric。

用法：
    python tools/probe.py                       # 列出所有音源、能力、来源文件
    python tools/probe.py netease 海屿你         # 搜索并解析第 1 首
    python tools/probe.py radio jazz --play 4   # 解析后真播 4 秒
    python tools/probe.py itunes jazz --index 2 --lyric

写插件时最常见的两类问题（接口 404 / 解析不出地址）在命令行就能看清，
不用反复开窗口点列表。
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.config import COVER_DIR, DATA_DIR, load_config  # noqa: E402
from app.core.plugin_mgr import PluginManager  # noqa: E402
from app.providers.base import Track  # noqa: E402


def build_manager():
    from PySide6.QtCore import QCoreApplication

    app = QCoreApplication.instance() or QCoreApplication(sys.argv[:1])
    cfg = load_config()
    ctx = SimpleNamespace(config=cfg, library=None, data_dir=DATA_DIR, cover_dir=COVER_DIR)
    pm = PluginManager(ctx)
    pm.load_all()
    return app, pm, cfg


def _width(text: str) -> int:
    import unicodedata

    return sum(2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1 for ch in str(text))


def pad(text: str, width: int) -> str:
    """按终端显示宽度补空格（中文占两格）。"""
    text = str(text)
    return text + " " * max(0, width - _width(text))


def print_providers(pm: PluginManager, root: Path) -> None:
    print(pad("ID", 12) + pad("名称", 26) + pad("版本", 9) + pad("能力", 38) + "来源")
    print("-" * 90)
    for info in pm.info():
        path = Path(info["file"])
        try:
            shown = path.relative_to(root)
        except ValueError:
            shown = path
        tag = {"custom": "自定义·JSON", "plugin": "外部·可更新"}.get(info.get("kind"), "内置")
        provider = pm.get(info["id"])
        caps = ", ".join(getattr(provider, "supports", ()) or ())
        print(pad(info["id"], 12) + pad(info["name"], 26) + pad(info["version"], 9)
              + pad(caps, 38) + f"{tag}  {shown}")
    if pm.errors:
        print("\n加载失败：")
        for name, msg in pm.errors:
            print(f"  {name}: {msg}")


def probe(pm: PluginManager, provider_id: str, keyword: str, page: int, limit: int,
          index: int, want_lyric: bool, play_seconds: int) -> int:
    provider = pm.get(provider_id)
    if provider is None:
        print(f"没有这个音源：{provider_id}（用 --list 看可用的）")
        return 1

    print(f"音源：{provider.name} ({provider.id}) v{provider.version}")
    print(f"能力：{', '.join(getattr(provider, 'supports', ()) or ())}")
    if not keyword:
        print("没给关键字，跳过搜索。")
        return 0

    t0 = time.time()
    try:
        tracks = provider.search(keyword, page, limit) or []
    except Exception as exc:
        print(f"搜索失败：{type(exc).__name__}: {exc}")
        return 1
    cost = time.time() - t0
    print(f"\n搜索「{keyword}」→ {len(tracks)} 条（{cost:.2f}s）")
    for i, track in enumerate(tracks):
        mark = "→" if i == index else " "
        print(f" {mark}[{i}] {pad(track.title[:30], 34)}{pad(track.artist[:20], 24)}"
              f"{track.duration:>5}s  url={'直链' if track.url else '待解析'}")

    if not tracks:
        return 0
    if not 0 <= index < len(tracks):
        print(f"\n索引 {index} 越界（共 {len(tracks)} 条）")
        return 1

    target: Track = tracks[index]
    print(f"\n解析 [{index}] {target.title} - {target.artist}")
    try:
        url = provider.resolve(target, "320k") or ""
    except Exception as exc:
        print(f"  ✗ {exc}")
        return 1
    if not url:
        print("  ✗ resolve 返回了空地址")
        return 1
    print(f"  ✓ {url[:100]}")

    try:
        import requests

        with requests.get(url, headers=provider.headers(target), timeout=20,
                          stream=True, allow_redirects=True) as resp:
            size = int(resp.headers.get("Content-Length") or 0)
            print(f"    状态 {resp.status_code} | {resp.headers.get('Content-Type')}"
                  f" | {size / 1024 / 1024:.2f}MB")
    except Exception as exc:
        print(f"    （直链探测失败，播放时再确认）{type(exc).__name__}: {exc}")

    if want_lyric:
        if "lyric" not in getattr(provider, "supports", ()):
            print("  该音源未声明 lyric 能力")
        else:
            lrc = provider.lyric(target)
            lines = [ln for ln in (lrc or "").splitlines() if ln.strip()]
            print(f"  歌词：{len(lines)} 行")
            for ln in lines[:2]:
                print(f"    {ln[:70]}")

    if play_seconds:
        return _play(pm, target, play_seconds)
    return 0


def _play(pm: PluginManager, track: Track, seconds: int) -> int:
    from PySide6.QtCore import QTimer, QUrl
    from PySide6.QtWidgets import QApplication
    from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer

    app = QApplication.instance() or QApplication(sys.argv[:1])
    provider = pm.get(track.provider_id)
    url = track.url or provider.resolve(track, "320k")
    player = QMediaPlayer()
    audio = QAudioOutput()
    audio.setVolume(0.3)
    player.setAudioOutput(audio)
    player.setSource(QUrl(url) if url.startswith("http") else QUrl.fromLocalFile(url))
    player.play()

    def report() -> None:
        print(f"\n播放 {seconds}s 后：{player.playbackState().name} | "
              f"position={player.position()}ms | duration={player.duration()}ms | "
              f"error={player.errorString() or '-'}")
        app.quit()

    QTimer.singleShot(int(seconds * 1000), report)
    app.exec()
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="命令行调试音源插件")
    ap.add_argument("provider", nargs="?", help="音源 id，省略则列出全部")
    ap.add_argument("keyword", nargs="?", default="", help="搜索关键字")
    ap.add_argument("--index", type=int, default=0, help="解析第几条结果（默认 0）")
    ap.add_argument("--limit", type=int, default=10, help="搜索条数（默认 10）")
    ap.add_argument("--page", type=int, default=1, help="页码（默认 1）")
    ap.add_argument("--lyric", action="store_true", help="顺带验证歌词")
    ap.add_argument("--play", type=int, default=0, metavar="秒", help="解析后真播 N 秒")
    args = ap.parse_args()

    _, pm, _cfg = build_manager()
    if not args.provider:
        print_providers(pm, ROOT)
        return 0
    return probe(pm, args.provider, args.keyword, args.page, args.limit,
                 args.index, args.lyric, args.play)


if __name__ == "__main__":
    raise SystemExit(main())
