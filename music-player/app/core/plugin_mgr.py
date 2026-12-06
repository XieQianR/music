"""音源插件管理器：扫描加载 / 重载 / 远程更新。

三个来源，按优先级从低到高：
  1. 内置 app/providers/*.py
  2. 自定义 data/custom_sources/*.json（JSON 描述，免写代码）
  3. 外部插件 data/plugins/*.py
同名 id 后者覆盖前者，因此远程更新只需把新文件丢进 data/plugins。
"""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import requests
from PySide6.QtCore import QObject, Signal

from ..config import BUILTIN_PROVIDER_DIR, CUSTOM_SOURCE_DIR, LX_SOURCE_DIR, PLUGIN_DIR
from ..providers.base import BaseProvider
from ..providers.custom_api import load_from_dir
from ..providers.lx_source import load_lx_dir


# providers 目录下不是音源插件的模块，扫描时跳过
_NOT_PROVIDERS = {"base.py", "custom_api.py", "lx_source.py"}


def _ver(v: str) -> tuple:
    parts = []
    for piece in str(v).split("."):
        digits = "".join(ch for ch in piece if ch.isdigit())
        parts.append(int(digits) if digits else 0)
    return tuple(parts)


class PluginManager(QObject):
    changed = Signal()

    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.providers: dict[str, BaseProvider] = {}
        self.sources: dict[str, Path] = {}
        self.kinds: dict[str, str] = {}          # builtin / custom / plugin
        self.errors: list[tuple[str, str]] = []
        self._modules: dict[str, object] = {}

    # ---------- 加载 ----------
    def load_all(self) -> dict:
        self.providers.clear()
        self.sources.clear()
        self.kinds.clear()
        self.errors.clear()
        self._modules.clear()
        for folder in (BUILTIN_PROVIDER_DIR, PLUGIN_DIR):
            if not folder.exists():
                continue
            for path in sorted(folder.glob("*.py")):
                if path.name.startswith("_") or path.name in _NOT_PROVIDERS:
                    continue
                self._load_file(path)
        self._load_custom_sources()
        self._load_lx_sources()
        self.changed.emit()
        return self.providers

    def _load_custom_sources(self) -> None:
        """data/custom_sources/*.json：JSON 描述的自定义音源。"""
        providers, sources, errors = load_from_dir(self.ctx, CUSTOM_SOURCE_DIR)
        for pid, provider in providers.items():
            provider.ctx = self.ctx
            self.providers[pid] = provider
            self.sources[pid] = sources[pid]
            self.kinds[pid] = "custom"
        self.errors.extend(errors)

    def _load_lx_sources(self) -> None:
        """data/lx_sources/*.json：LX（洛雪）格式的 JS 脚本音源。"""
        providers, sources, errors = load_lx_dir(self.ctx, LX_SOURCE_DIR)
        for pid, provider in providers.items():
            provider.ctx = self.ctx
            self.providers[pid] = provider
            self.sources[pid] = sources[pid]
            self.kinds[pid] = "lx"
        self.errors.extend(errors)

    def _load_file(self, path: Path) -> None:
        try:
            mod_name = f"music_src_{path.stem}_{abs(hash(str(path))) % 100000}"
            spec = importlib.util.spec_from_file_location(mod_name, path)
            if spec is None or spec.loader is None:
                raise RuntimeError("无法创建模块规格")
            module = importlib.util.module_from_spec(spec)
            # 关键：让插件里的 `from .base import ...` 能解析到 app.providers.base
            module.__package__ = "app.providers"
            sys.modules[mod_name] = module
            spec.loader.exec_module(module)

            obj = None
            if hasattr(module, "create"):
                obj = module.create(self.ctx)
            elif hasattr(module, "PROVIDER"):
                obj = module.PROVIDER
                if isinstance(obj, type):
                    obj = obj(self.ctx)
            if obj is None:
                raise RuntimeError("插件未提供 create(ctx) 或 PROVIDER")
            if not getattr(obj, "id", ""):
                raise RuntimeError("插件缺少 id 属性")

            obj.ctx = self.ctx
            self.providers[obj.id] = obj
            self.sources[obj.id] = path
            self.kinds[obj.id] = "plugin" if path.parent == PLUGIN_DIR else "builtin"
            self._modules[obj.id] = module
        except Exception as exc:
            self.errors.append((path.name, f"{type(exc).__name__}: {exc}"))

    def reload(self, provider_id: str | None = None) -> None:
        if provider_id and provider_id in self.sources:
            self._load_file(self.sources[provider_id])
        else:
            self.load_all()
            return
        self.changed.emit()

    # ---------- 查询 ----------
    def get(self, provider_id: str) -> BaseProvider | None:
        return self.providers.get(provider_id)

    def ordered(self) -> list[BaseProvider]:
        local = self.providers.get("local")
        rest = [p for k, p in self.providers.items() if k != "local"]
        rest.sort(key=lambda p: (p.name or p.id))
        return ([local] if local else []) + rest

    def info(self) -> list[dict]:
        rows = []
        for p in self.ordered():
            src = self.sources.get(p.id)
            kind = self.kinds.get(p.id, "builtin")
            rows.append({
                "id": p.id,
                "name": p.name,
                "version": p.version,
                "description": p.description,
                "file": str(src) if src else "",
                "kind": kind,
                "external": kind == "plugin",
                "custom": kind in ("custom", "lx"),
                "editable": kind in ("custom", "lx"),
            })
        return rows

    # ---------- 远程更新 ----------
    def check_updates(self, manifest_url: str) -> tuple[list[str], list[str]]:
        """从更新清单拉取插件新版本，返回 (已更新, 错误)。"""
        updated: list[str] = []
        errors: list[str] = []
        url = (manifest_url or "").strip()
        if not url:
            return [], ["未配置更新源地址"]

        try:
            resp = requests.get(url, timeout=15)
            resp.raise_for_status()
            data = resp.json()
        except Exception as exc:
            return [], [f"拉取清单失败: {exc}"]

        items = data.get("plugins", []) if isinstance(data, dict) else data
        if not isinstance(items, list):
            return [], ["清单格式不正确，应为 {\"plugins\": [...]}"]

        PLUGIN_DIR.mkdir(parents=True, exist_ok=True)
        for item in items:
            if not isinstance(item, dict):
                continue
            pid = str(item.get("id", "")).strip()
            new_ver = str(item.get("version", "0")).strip()
            dl_url = str(item.get("url", "")).strip()
            if not pid or not dl_url:
                continue
            current = self.providers.get(pid)
            if current and _ver(current.version) >= _ver(new_ver):
                continue
            try:
                payload = requests.get(dl_url, timeout=30)
                payload.raise_for_status()
                target = PLUGIN_DIR / f"{pid}.py"
                target.write_bytes(payload.content)
                self._load_file(target)
                updated.append(f"{pid} → {new_ver}")
            except Exception as exc:
                errors.append(f"{pid}: {exc}")

        if updated:
            self.changed.emit()
        return updated, errors
