"""音乐桌面播放器 · 入口。"""
from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.core.quiet import tame_ffmpeg_logs  # noqa: E402

# 必须在 Qt 加载多媒体后端之前执行：只留 ffmpeg 的警告/错误，去掉流信息噪音
tame_ffmpeg_logs()

from PySide6.QtWidgets import QApplication  # noqa: E402

from app.config import (  # noqa: E402
    COVER_DIR, DB_FILE, DEFAULT_CONFIG, DATA_DIR, load_config,
)
from app.core.downloader import DownloadManager  # noqa: E402
from app.core.library import Library  # noqa: E402
from app.core.playback import Playback  # noqa: E402
from app.core.plugin_mgr import PluginManager  # noqa: E402
from app.providers.base import Track  # noqa: E402
from app.ui.icons import icon  # noqa: E402
from app.ui.main_window import MainWindow  # noqa: E402
from app.ui.theme import ACCENT, apply_theme  # noqa: E402


def main() -> int:
    cfg = load_config()
    cfg.setdefault("download_dir", DEFAULT_CONFIG["download_dir"])

    app = QApplication(sys.argv)
    app.setApplicationName("音乐桌面播放器")
    app.setApplicationDisplayName("音乐")
    apply_theme(app)
    app.setWindowIcon(icon("note", ACCENT, 96))

    library = Library(DB_FILE, COVER_DIR)
    ctx = SimpleNamespace(
        config=cfg,
        library=library,
        data_dir=DATA_DIR,
        cover_dir=COVER_DIR,
    )
    plugins = PluginManager(ctx)
    plugins.load_all()

    def resolve(track: Track) -> str:
        provider = plugins.get(track.provider_id)
        if provider is None:
            return track.url
        return provider.resolve(track, cfg.get("quality", "320k"))

    playback = Playback(resolver=resolve, volume=float(cfg.get("volume", 0.65)))
    downloads = DownloadManager(cfg["download_dir"], cfg.get("quality", "320k"))

    window = MainWindow(cfg, library, plugins, playback, downloads)
    window.show()

    code = app.exec()
    downloads.shutdown()
    library.close()
    return code


if __name__ == "__main__":
    sys.exit(main())
