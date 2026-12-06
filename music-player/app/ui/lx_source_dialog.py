"""添加 / 编辑 JS 脚本音源（洛雪 LX Music 格式）。

粘一个脚本地址就行 —— 下载、试运行、读出它支持哪些平台，随时可以重新拉取更新。
比 JSON 描述音源强的地方：脚本是代码，能做多源回退、加解密、签名、歌词转码。
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QComboBox, QDialog, QFileDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit,
    QMessageBox, QPlainTextEdit, QPushButton, QVBoxLayout,
)

from ..providers.lx_source import LxProvider, fetch_script, make_id

QUALITY_CHOICES = [
    ("128k", "128k（标准）"),
    ("320k", "320k（高）"),
    ("flac", "flac（无损）"),
    ("flac24bit", "flac24bit（Hi-Res）"),
]


class LxSourceDialog(QDialog):
    def __init__(self, parent=None, spec: Optional[dict] = None):
        super().__init__(parent)
        self.setWindowTitle("添加 JS 音源")
        self.setObjectName("CustomDialog")
        self.resize(720, 640)
        self._origin_id = str((spec or {}).get("id") or "")
        self._origin_platform = str((spec or {}).get("platform") or "")
        self._script = str((spec or {}).get("script") or "")
        self._spec: dict = {}

        outer = QVBoxLayout(self)
        outer.setContentsMargins(18, 16, 18, 14)
        outer.setSpacing(10)

        head = QLabel("JS 脚本音源")
        head.setObjectName("SectionTitle")
        outer.addWidget(head)
        tip = QLabel(
            "支持洛雪音乐（LX Music）格式的音源脚本：给它一个 .js 地址，"
            "程序下载后在本地沙箱里运行，搜索 / 取直链 / 歌词都由脚本来做。\n"
            "GitHub 直连不通时会自动改走镜像。")
        tip.setObjectName("HintLabel")
        tip.setWordWrap(True)
        outer.addWidget(tip)

        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight)
        form.setHorizontalSpacing(12)
        form.setVerticalSpacing(10)

        self.name_edit = QLineEdit(str((spec or {}).get("name") or ""))
        self.name_edit.setPlaceholderText("给这个音源起个名字，比如：非常刀（聚合）")
        form.addRow("名称", self.name_edit)

        url_line = QHBoxLayout()
        self.url_edit = QLineEdit(str((spec or {}).get("url") or ""))
        self.url_edit.setPlaceholderText(
            "https://raw.githubusercontent.com/xxx/xxx/main/xxx/latest.js")
        pick_file = QPushButton(" 本地文件")
        pick_file.setObjectName("GhostButton")
        pick_file.clicked.connect(self._pick_local_file)
        fetch_btn = QPushButton(" 下载并读取")
        fetch_btn.setIcon(self._icon("download"))
        fetch_btn.clicked.connect(self._fetch)
        url_line.addWidget(self.url_edit, 1)
        url_line.addWidget(pick_file)
        url_line.addWidget(fetch_btn)
        form.addRow("脚本地址", url_line)

        self.platform_box = QComboBox()
        self.platform_box.setMinimumWidth(240)
        form.addRow("默认平台", self.platform_box)

        self.quality_box = QComboBox()
        for key, label in QUALITY_CHOICES:
            self.quality_box.addItem(label, key)
        want_q = str((spec or {}).get("quality") or "320k")
        idx = self.quality_box.findData(want_q)
        self.quality_box.setCurrentIndex(max(0, idx))
        form.addRow("默认音质", self.quality_box)

        outer.addLayout(form)

        test_line = QHBoxLayout()
        self.test_kw = QLineEdit()
        self.test_kw.setPlaceholderText("测试关键词，比如：告白气球")
        self.test_kw.returnPressed.connect(self._run_test)
        test_btn = QPushButton(" 测试搜索")
        test_btn.clicked.connect(self._run_test)
        test_line.addWidget(self.test_kw, 1)
        test_line.addWidget(test_btn)
        outer.addLayout(test_line)

        self.out = QPlainTextEdit()
        self.out.setObjectName("TestOutput")
        self.out.setReadOnly(True)
        self.out.setPlaceholderText("下载脚本后这里会列出它支持的平台；点「测试搜索」可以当场验证。")
        outer.addWidget(self.out, 1)

        bottom = QHBoxLayout()
        bottom.addStretch(1)
        cancel = QPushButton("取消")
        cancel.setObjectName("GhostButton")
        cancel.clicked.connect(self.reject)
        ok = QPushButton("保存")
        ok.clicked.connect(self._on_save)
        bottom.addWidget(cancel)
        bottom.addWidget(ok)
        outer.addLayout(bottom)

        if self._script:
            self._apply_script(self._script, "（本地缓存）")

    # ---------- 小工具 ----------
    @staticmethod
    def _icon(name: str):
        try:
            from . import icons
            from .theme import TEXT
            return icons.icon(name, TEXT, 13)
        except Exception:
            return None

    def _log(self, text: str) -> None:
        self.out.appendPlainText(text)

    # ---------- 读脚本 ----------
    def _pick_local_file(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "选择 LX 音源脚本", str(Path.home()), "JS 脚本 (*.js);;所有文件 (*.*)")
        if not path:
            return
        try:
            text = Path(path).read_text(encoding="utf-8", errors="replace")
        except Exception as exc:
            QMessageBox.warning(self, "读取失败", f"{type(exc).__name__}: {exc}")
            return
        self.url_edit.setText(path)
        self._apply_script(text, path)

    def _fetch(self) -> None:
        url = self.url_edit.text().strip()
        if not url:
            QMessageBox.information(self, "先填地址", "粘贴音源脚本的 .js 地址，或点「本地文件」。")
            return
        if url.lower().endswith(".json"):
            QMessageBox.warning(
                self, "地址不对",
                "这看起来是「JSON 描述音源」的地址。\n"
                "那个用左边的「添加自定义音源」；这里要的是洛雪格式的 .js 脚本。")
            return
        if not url.lower().startswith(("http://", "https://")):
            return self._pick_local_file()

        QGuiApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        self.out.setPlainText("正在下载脚本…（直连失败会自动换镜像，可能要十几秒）")
        try:
            text, used = fetch_script(url)
        except Exception as exc:
            QGuiApplication.restoreOverrideCursor()
            self.out.setPlainText(f"下载失败：{exc}")
            return
        QGuiApplication.restoreOverrideCursor()
        self._apply_script(text, used)

    def _apply_script(self, text: str, source: str) -> None:
        """试跑一遍脚本，把平台清单填进下拉框。"""
        self._script = text
        QGuiApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            provider = LxProvider(None, {"id": "probe", "name": "probe", "script": text})
        except Exception as exc:
            QGuiApplication.restoreOverrideCursor()
            self._script = ""
            self.platform_box.clear()
            self.out.setPlainText(f"脚本跑不起来：{type(exc).__name__}: {exc}")
            return
        QGuiApplication.restoreOverrideCursor()

        logs = provider.runtime.logs()
        platforms = provider.search_platforms()
        keep = self.platform_box.currentData() or self._origin_platform
        self.platform_box.clear()
        for key in platforms:
            self.platform_box.addItem(f"{provider.platform_label(key)}（{key}）", key)
        if keep:
            idx = self.platform_box.findData(keep)
            if idx >= 0:
                self.platform_box.setCurrentIndex(idx)

        lines = [f"已载入脚本：{source}", f"脚本大小 {len(text)} 字符"]
        if logs:
            lines.append("脚本输出：" + " / ".join(logs[:3]))
        if platforms:
            lines.append("可搜索的平台：" + "、".join(
                provider.platform_label(k) for k in platforms))
        else:
            lines.append("这个脚本没有能搜索的平台，只能拿来解析直链，不能单独作为音源。")
        only_url = [k for k in provider.platforms if k not in platforms]
        if only_url:
            lines.append("仅支持取直链：" + "、".join(provider.platform_label(k) for k in only_url))
        self.out.setPlainText("\n".join(lines))

        if not self.name_edit.text().strip():
            title = next((v for v in logs if v.strip()), "")
            self.name_edit.setText(title.replace("[", "").split("]")[0].strip()
                                   if title else "JS 音源")

    # ---------- 测试 ----------
    def _run_test(self) -> None:
        if not self._script:
            QMessageBox.information(self, "先下载脚本", "先点「下载并读取」，让脚本跑起来。")
            return
        plat = self.platform_box.currentData()
        if not plat:
            self.out.appendPlainText("\n这个脚本没有可搜索的平台。")
            return
        keyword = self.test_kw.text().strip() or "告白气球"
        self.out.appendPlainText(f"\n正在用「{self.platform_box.currentText()}」搜「{keyword}」…")
        QGuiApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            provider = LxProvider(None, {
                "id": "probe", "name": "probe", "script": self._script,
                "platform": plat, "quality": self.quality_box.currentData(),
            })
            tracks = provider.search(keyword, 1, 5)
            self.out.appendPlainText(f"搜索成功：{len(tracks)} 条")
            for i, t in enumerate(tracks[:5]):
                self.out.appendPlainText(
                    f"  [{i}] {t.title[:34]} | {t.artist[:14]} | {t.album[:14]} | {t.duration}s")
            if tracks:
                try:
                    url = provider.resolve(tracks[0])
                    self.out.appendPlainText(f"解析 [0] 成功：{url[:120]}")
                except Exception as exc:
                    self.out.appendPlainText(f"解析 [0] 失败：{exc}")
        except Exception as exc:
            self.out.appendPlainText(f"搜索失败：{type(exc).__name__}: {exc}")
        finally:
            QGuiApplication.restoreOverrideCursor()

    # ---------- 保存 ----------
    def _on_save(self) -> None:
        if not self._script:
            QMessageBox.warning(self, "还没有脚本", "点「下载并读取」，先让脚本成功跑一次。")
            return
        name = self.name_edit.text().strip()
        if not name:
            QMessageBox.warning(self, "缺名称", "给这个音源起个名字。")
            return
        plat = self.platform_box.currentData() or ""
        if not plat:
            QMessageBox.warning(
                self, "缺平台", "脚本里没有可搜索的平台，没法当音源用。")
            return
        pid = self._origin_id or make_id(name, self.url_edit.text())
        self._spec = {
            "id": pid,
            "name": name,
            "url": self.url_edit.text().strip(),
            "platform": plat,
            "quality": self.quality_box.currentData(),
            "script": self._script,
            "fetched_from": "",
        }
        self.accept()

    def result_spec(self) -> dict:
        return self._spec

    def result_old_id(self) -> str:
        return self._origin_id
