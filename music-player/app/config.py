"""全局配置与路径管理。

所有可写数据都放在工程根目录的 data/ 下，便于整体拷贝/备份。
"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

DATA_DIR = ROOT / "data"
CACHE_DIR = DATA_DIR / "cache"
COVER_DIR = CACHE_DIR / "covers"
LYRIC_DIR = DATA_DIR / "lyrics"
PLUGIN_DIR = DATA_DIR / "plugins"          # 外部/更新插件放这里，优先级高于内置
CUSTOM_SOURCE_DIR = DATA_DIR / "custom_sources"   # 自定义音源（JSON 描述，免写代码）
LX_SOURCE_DIR = DATA_DIR / "lx_sources"    # JS 脚本音源（洛雪 LX 格式，粘地址即可）
DB_FILE = DATA_DIR / "music.db"
CONFIG_FILE = DATA_DIR / "config.json"

BUILTIN_PROVIDER_DIR = ROOT / "app" / "providers"

DEFAULT_CONFIG = {
    "music_folders": ["D:/Music"],
    "download_dir": "D:/Music/download",
    "current_provider": "local",
    "volume": 0.65,
    "play_mode": "list_loop",     # list_loop | single_loop | shuffle
    "quality": "320k",
    "plugin_update_url": "",      # 音源插件更新清单地址（JSON）
}


def ensure_dirs() -> None:
    for d in (DATA_DIR, CACHE_DIR, COVER_DIR, LYRIC_DIR, PLUGIN_DIR, CUSTOM_SOURCE_DIR):
        d.mkdir(parents=True, exist_ok=True)
    Path(DEFAULT_CONFIG["download_dir"]).mkdir(parents=True, exist_ok=True)


def load_config() -> dict:
    ensure_dirs()
    cfg = dict(DEFAULT_CONFIG)
    if CONFIG_FILE.exists():
        try:
            cfg.update(json.loads(CONFIG_FILE.read_text("utf-8")))
        except Exception:
            pass
    return cfg


def save_config(cfg: dict) -> None:
    ensure_dirs()
    CONFIG_FILE.write_text(
        json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8"
    )
