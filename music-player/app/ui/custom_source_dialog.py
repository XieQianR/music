"""添加 / 编辑自定义音源（JSON 描述，不写代码）。

对话框分三个页签，字段和 data/custom_sources/*.json 里的键一一对应，
保存后写入 JSON 文件并让插件管理器热加载。
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit,
    QMessageBox, QPlainTextEdit, QPushButton, QScrollArea, QTabWidget, QVBoxLayout,
    QWidget,
)

from ..providers.custom_api import DEFAULT_UA, CustomApiProvider, validate_spec

EXAMPLE = {
    "id": "radio_diy",
    "name": "网络电台（示例）",
    "version": "1.0.0",
    "description": "radio-browser.info 公开接口，搜索电台并直接播放",
    "supports": ["search", "stream"],
    "headers": {"User-Agent": DEFAULT_UA},
    "search": {
        "url": ("https://de1.api.radio-browser.info/json/stations/search"
                "?name={kw}&limit={limit}&hidebroken=true&order=clickcount&reverse=true"),
        "list_path": "",
        "duration_unit": "s",
        "map": {
            "id": "stationuuid",
            "title": "name",
            "artist": "country",
            "album": "tags",
            "url": "url_resolved",
            "cover": "favicon",
        },
    },
    "stream": {"check": False},
}


class CustomSourceDialog(QDialog):
    def __init__(self, parent=None, spec: Optional[dict] = None):
        super().__init__(parent)
        self.setWindowTitle("自定义音源")
        self.setObjectName("CustomDialog")
        self.resize(760, 700)
        self._origin_id = str((spec or {}).get("id") or "")

        outer = QVBoxLayout(self)
        outer.setContentsMargins(18, 16, 18, 14)
        outer.setSpacing(10)

        head = QLabel("自定义音源")
        head.setObjectName("SectionTitle")
        outer.addWidget(head)
        hint = QLabel(
            "填一个返回 JSON 的搜索接口就能加音源，不用写代码。"
            "保存后写入 data/custom_sources/，立即出现在顶部音源下拉里。"
        )
        hint.setObjectName("Hint")
        hint.setWordWrap(True)
        outer.addWidget(hint)

        self.tabs = QTabWidget()
        self.tabs.addTab(self._scrollable(self._build_basic()), "基本信息")
        self.tabs.addTab(self._scrollable(self._build_search()), "搜索与字段映射")
        self.tabs.addTab(self._scrollable(self._build_stream()), "播放与歌词")
        outer.addWidget(self.tabs, 1)

        self.test_out = QPlainTextEdit()
        self.test_out.setReadOnly(True)
        self.test_out.setFixedHeight(96)
        self.test_out.setPlaceholderText("点「测试搜索」后，这里显示前几条结果和解析出的播放地址")
        outer.addWidget(self.test_out)

        row = QHBoxLayout()
        test_kw = QLabel("测试关键字")
        test_kw.setObjectName("Hint")
        self.test_kw = QLineEdit("jazz")
        self.test_kw.setFixedWidth(150)
        example_btn = QPushButton("填入示例")
        example_btn.setObjectName("GhostButton")
        example_btn.clicked.connect(self._fill_example)
        test_btn = QPushButton("测试搜索")
        test_btn.clicked.connect(self._run_test)
        row.addWidget(test_kw)
        row.addWidget(self.test_kw)
        row.addWidget(example_btn)
        row.addWidget(test_btn)
        row.addStretch(1)
        cancel = QPushButton("取消")
        cancel.setObjectName("GhostButton")
        cancel.clicked.connect(self.reject)
        save = QPushButton("保存")
        save.clicked.connect(self._on_save)
        row.addWidget(cancel)
        row.addWidget(save)
        outer.addLayout(row)

        if spec:
            self._load_spec(spec)
            self._home_cursors()

    def _home_cursors(self) -> None:
        """长地址默认显示末尾（光标在尾部），回到开头更好核对。"""
        for widget in (self.search_edit, self.stream_edit, self.lyric_edit, self.ua_edit):
            widget.setCursorPosition(0)

    # ---------- 界面 ----------
    def _scrollable(self, inner: QWidget) -> QScrollArea:
        """页签内容在矮窗口里也能滚到底，不会出现填不进去的字段。"""
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setFrameShape(QScrollArea.Shape.NoFrame)
        area.setWidget(inner)
        return area

    def _build_basic(self) -> QWidget:
        page = QWidget()
        outer = QVBoxLayout(page)
        outer.setContentsMargins(14, 14, 14, 12)
        outer.setSpacing(10)

        form = QFormLayout()
        form.setSpacing(10)

        self.id_edit = QLineEdit()
        self.id_edit.setPlaceholderText("英文小写，如 mysource；同名会覆盖已有音源")
        self.name_edit = QLineEdit()
        self.name_edit.setPlaceholderText("显示在音源下拉里的名字")
        self.desc_edit = QLineEdit()
        self.desc_edit.setPlaceholderText("可选，一句话说明")
        self.download_check = QCheckBox("支持下载到本地")
        self.lyric_check = QCheckBox("支持获取歌词")
        self.download_check.setChecked(True)

        caps = QHBoxLayout()
        caps.addWidget(self.download_check)
        caps.addWidget(self.lyric_check)
        caps.addStretch(1)

        form.addRow("音源 ID", self.id_edit)
        form.addRow("显示名称", self.name_edit)
        form.addRow("说明", self.desc_edit)
        form.addRow("能力", caps)
        outer.addLayout(form)

        tips = QLabel(
            "怎么填\n"
            "1. 先找到目标站点的搜索接口（浏览器 F12 → Network 里搜一次就能看到）。\n"
            "2. 把地址里的关键字、页码、条数换成 {kw} {page} {limit}。\n"
            "3. 「搜索与字段映射」里填返回结果里每首歌的字段路径，形如 data.songs / album.name。\n"
            "4. 点「测试搜索」能列出结果并解析出播放地址，说明配置对了，再保存。\n\n"
            "拿不到直链的站点（例如需要登录/加密的），用 JSON 描述做不到，请改用 .py 插件。"
        )
        tips.setObjectName("Hint")
        tips.setWordWrap(True)
        outer.addWidget(tips)
        outer.addStretch(1)
        return page

    def _build_search(self) -> QWidget:
        page = QWidget()
        outer = QVBoxLayout(page)
        outer.setContentsMargins(14, 14, 14, 10)
        outer.setSpacing(8)

        form = QFormLayout()
        form.setSpacing(8)
        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText(
            "https://api.example.com/search?q={kw}&page={page}&limit={limit}")
        self.method_box = QComboBox()
        self.method_box.addItems(["GET", "POST"])
        self.body_edit = QLineEdit()
        self.body_edit.setPlaceholderText('POST 时填请求体，如 {"q":"{kw}","limit":{limit}}')
        self.list_edit = QLineEdit()
        self.list_edit.setPlaceholderText("结果列表路径，如 data.songs；返回就是数组则留空")
        self.unit_box = QComboBox()
        self.unit_box.addItems(["秒 (s)", "毫秒 (ms)"])

        form.addRow("搜索地址 *", self.search_edit)
        form.addRow("请求方法", self.method_box)
        form.addRow("请求体", self.body_edit)
        form.addRow("结果列表路径", self.list_edit)
        form.addRow("时长单位", self.unit_box)
        outer.addLayout(form)

        title = QLabel("字段映射：左边是播放器字段，右边填它在单条结果里的取值路径")
        title.setObjectName("Hint")
        title.setWordWrap(True)
        outer.addWidget(title)

        def line(placeholder: str) -> QLineEdit:
            w = QLineEdit()
            w.setPlaceholderText(placeholder)
            return w

        self.map_id = line("id")
        self.map_title = line("name")
        self.map_artist = line("artists[0].name")
        self.map_album = line("album.name")
        self.map_duration = line("duration")
        self.map_cover = line("pic_url")
        self.map_url = line("结果里已有直链就填这里")

        left = QFormLayout()
        left.setSpacing(8)
        left.addRow("ID", self.map_id)
        left.addRow("标题 *", self.map_title)
        left.addRow("歌手", self.map_artist)
        left.addRow("专辑", self.map_album)

        right = QFormLayout()
        right.setSpacing(8)
        right.addRow("时长", self.map_duration)
        right.addRow("封面", self.map_cover)
        right.addRow("直链", self.map_url)

        cols = QHBoxLayout()
        cols.setSpacing(18)
        cols.addLayout(left, 1)
        cols.addLayout(right, 1)
        outer.addLayout(cols)
        outer.addStretch(1)
        return page

    def _build_stream(self) -> QWidget:
        page = QWidget()
        form = QFormLayout(page)
        form.setContentsMargins(14, 16, 14, 12)
        form.setSpacing(10)

        self.stream_edit = QLineEdit()
        self.stream_edit.setPlaceholderText(
            "https://api.example.com/play?id={id}，也可用 {raw.xxx} 取原始字段")
        self.stream_field_edit = QLineEdit()
        self.stream_field_edit.setPlaceholderText("或者直接填结果里的直链字段名")
        self.check_box = QCheckBox("播放前探测地址是否真的是音频（推荐）")
        self.check_box.setChecked(True)

        self.lyric_edit = QLineEdit()
        self.lyric_edit.setPlaceholderText("https://api.example.com/lyric?id={id}")
        self.lyric_path_edit = QLineEdit()
        self.lyric_path_edit.setPlaceholderText("歌词文本的路径，如 lrc.lyric；返回纯文本则留空")
        self.referer_edit = QLineEdit()
        self.referer_edit.setPlaceholderText("很多接口校验来源，如 https://music.163.com/")
        self.ua_edit = QLineEdit(DEFAULT_UA)

        form.addRow("播放地址模板", self.stream_edit)
        form.addRow("直链字段", self.stream_field_edit)
        form.addRow("", self.check_box)
        form.addRow("歌词地址模板", self.lyric_edit)
        form.addRow("歌词路径", self.lyric_path_edit)
        form.addRow("Referer", self.referer_edit)
        form.addRow("User-Agent", self.ua_edit)
        form.addRow("", QLabel(""))
        return page

    # ---------- 数据 ----------
    def _load_spec(self, spec: dict) -> None:
        self.id_edit.setText(str(spec.get("id") or ""))
        self.name_edit.setText(str(spec.get("name") or ""))
        self.desc_edit.setText(str(spec.get("description") or ""))
        caps = tuple(spec.get("supports") or ())
        self.download_check.setChecked("download" in caps)
        self.lyric_check.setChecked("lyric" in caps)

        search = spec.get("search") or {}
        self.search_edit.setText(str(search.get("url") or ""))
        self.method_box.setCurrentText(str(search.get("method") or "GET").upper())
        self.body_edit.setText(str(search.get("body") or ""))
        self.list_edit.setText(str(search.get("list_path") or ""))
        self.unit_box.setCurrentIndex(1 if str(search.get("duration_unit")) == "ms" else 0)
        m = search.get("map") or {}
        self.map_id.setText(str(m.get("id") or ""))
        self.map_title.setText(str(m.get("title") or ""))
        self.map_artist.setText(str(m.get("artist") or ""))
        self.map_album.setText(str(m.get("album") or ""))
        self.map_duration.setText(str(m.get("duration") or ""))
        self.map_cover.setText(str(m.get("cover") or ""))
        self.map_url.setText(str(m.get("url") or ""))

        stream = spec.get("stream") or {}
        self.stream_edit.setText(str(stream.get("url") or ""))
        self.stream_field_edit.setText(str(stream.get("field") or ""))
        self.check_box.setChecked(bool(stream.get("check", True)))

        lyric = spec.get("lyric") or {}
        self.lyric_edit.setText(str(lyric.get("url") or ""))
        self.lyric_path_edit.setText(str(lyric.get("path") or ""))

        headers = spec.get("headers") or {}
        self.referer_edit.setText(str(headers.get("Referer") or ""))
        self.ua_edit.setText(str(headers.get("User-Agent") or DEFAULT_UA))

    def spec(self) -> dict:
        headers = {"User-Agent": self.ua_edit.text().strip() or DEFAULT_UA}
        referer = self.referer_edit.text().strip()
        if referer:
            headers["Referer"] = referer

        supports = ["search", "stream"]
        if self.download_check.isChecked():
            supports.append("download")
        if self.lyric_check.isChecked():
            supports.append("lyric")

        mapping = {}
        for key, widget in (
            ("id", self.map_id), ("title", self.map_title), ("artist", self.map_artist),
            ("album", self.map_album), ("duration", self.map_duration),
            ("cover", self.map_cover), ("url", self.map_url),
        ):
            text = widget.text().strip()
            if text:
                mapping[key] = text

        search = {
            "url": self.search_edit.text().strip(),
            "method": self.method_box.currentText(),
            "list_path": self.list_edit.text().strip(),
            "duration_unit": "ms" if self.unit_box.currentIndex() == 1 else "s",
            "map": mapping,
        }
        body = self.body_edit.text().strip()
        if body:
            search["body"] = body

        stream = {"check": self.check_box.isChecked()}
        if self.stream_edit.text().strip():
            stream["url"] = self.stream_edit.text().strip()
        if self.stream_field_edit.text().strip():
            stream["field"] = self.stream_field_edit.text().strip()

        data = {
            "id": self.id_edit.text().strip(),
            "name": self.name_edit.text().strip() or self.id_edit.text().strip(),
            "version": "1.0.0",
            "supports": supports,
            "headers": headers,
            "search": search,
            "stream": stream,
        }
        desc = self.desc_edit.text().strip()
        if desc:
            data["description"] = desc
        if self.lyric_edit.text().strip():
            lyric = {"url": self.lyric_edit.text().strip()}
            if self.lyric_path_edit.text().strip():
                lyric["path"] = self.lyric_path_edit.text().strip()
            data["lyric"] = lyric
        return data

    # ---------- 动作 ----------
    def _fill_example(self) -> None:
        self.id_edit.setText(EXAMPLE["id"])
        self.name_edit.setText(EXAMPLE["name"])
        self.desc_edit.setText(EXAMPLE["description"])
        self.download_check.setChecked(False)
        self.lyric_check.setChecked(False)
        search = EXAMPLE["search"]
        self.search_edit.setText(search["url"])
        self.method_box.setCurrentText("GET")
        self.body_edit.clear()
        self.list_edit.setText(search["list_path"])
        self.unit_box.setCurrentIndex(0)
        m = search["map"]
        self.map_id.setText(m["id"])
        self.map_title.setText(m["title"])
        self.map_artist.setText(m["artist"])
        self.map_album.setText(m["album"])
        self.map_duration.setText("")
        self.map_cover.setText(m["cover"])
        self.map_url.setText(m["url"])
        self.stream_edit.clear()
        self.stream_field_edit.clear()
        self.check_box.setChecked(False)
        self.lyric_edit.clear()
        self.lyric_path_edit.clear()
        self.referer_edit.clear()
        self.ua_edit.setText(DEFAULT_UA)
        self._home_cursors()
        self.test_out.setPlainText("已填入示例：radio-browser 公开电台接口。点「测试搜索」看效果。")

    def _run_test(self) -> None:
        spec = self.spec()
        problem = validate_spec(spec)
        if problem:
            self.test_out.setPlainText(f"配置有问题：{problem}")
            return
        keyword = self.test_kw.text().strip() or "test"
        self.test_out.setPlainText(f"正在搜索「{keyword}」…")
        QGuiApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        provider = CustomApiProvider(None, spec)
        lines = []
        try:
            tracks = provider.search(keyword, 1, 5)
            lines.append(f"搜索成功：{len(tracks)} 条")
            for i, t in enumerate(tracks[:5]):
                lines.append(
                    f"  [{i}] {t.title[:38]} | {t.artist[:16]} | {t.album[:16]} | {t.duration}s")
            if tracks:
                first = tracks[0]
                try:
                    url = provider.resolve(first)
                    lines.append(f"\n解析 [{0}] 成功：{url[:110]}")
                except Exception as exc:
                    lines.append(f"\n解析失败：{exc}")
        except Exception as exc:
            lines.append(f"搜索失败：{type(exc).__name__}: {exc}")
        finally:
            QGuiApplication.restoreOverrideCursor()
        self.test_out.setPlainText("\n".join(lines))

    def _on_save(self) -> None:
        spec = self.spec()
        problem = validate_spec(spec)
        if problem:
            QMessageBox.warning(self, "配置不完整", problem)
            self.tabs.setCurrentIndex(1 if "search" in problem or "list" in problem else 0)
            return
        self._spec = spec
        self._old_id = self._origin_id
        self.accept()

    def result_spec(self) -> dict:
        return getattr(self, "_spec", {})

    def result_old_id(self) -> str:
        return getattr(self, "_old_id", "")


def save_spec(folder: Path, spec: dict, old_id: str = "") -> Path:
    """把 spec 写到 folder/<id>.json；id 改过就顺手清掉旧文件。"""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"{spec['id']}.json"
    target.write_text(json.dumps(spec, ensure_ascii=False, indent=2), encoding="utf-8")
    if old_id and old_id != spec["id"]:
        old = folder / f"{old_id}.json"
        if old.exists():
            old.unlink()
    return target
