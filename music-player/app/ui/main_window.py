"""主窗口：顶部搜索栏 + 侧边导航 + 四个页面 + 底部播放条 + 右侧歌词。"""
from __future__ import annotations

from pathlib import Path
from typing import List, Optional

from PySide6.QtCore import QSize, Qt, QThread, QTimer, QUrl, Signal
from PySide6.QtGui import QAction, QDesktopServices, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QFileDialog, QFrame, QHBoxLayout, QHeaderView,
    QLabel, QLineEdit, QListWidget, QMainWindow, QMenu, QMessageBox, QPushButton,
    QScrollArea, QStackedWidget, QTableView, QTableWidget, QTableWidgetItem,
    QVBoxLayout, QWidget,
)

from ..config import CUSTOM_SOURCE_DIR, LX_SOURCE_DIR, PLUGIN_DIR, save_config
from ..core.downloader import DownloadManager
from ..core.library import Library, ScanWorker
from ..core.playback import MODE_LABEL, Playback
from ..core.plugin_mgr import PluginManager
from ..providers.base import Track
from . import icons
from .custom_source_dialog import CustomSourceDialog, save_spec
from .lx_source_dialog import LxSourceDialog
from ..providers.lx_source import save_lx_spec
from .models import TrackModel, fmt_duration
from .theme import ACCENT, SUB, TEXT
from .widgets import IconButton, LyricPanel, NavButton, PlayerBar

TABLE_COLUMNS = ((0, 44, QHeaderView.ResizeMode.Fixed),
                 (1, 0, QHeaderView.ResizeMode.Stretch),
                 (2, 140, QHeaderView.ResizeMode.Interactive),
                 (3, 150, QHeaderView.ResizeMode.Interactive),
                 (4, 68, QHeaderView.ResizeMode.Fixed),
                 (5, 92, QHeaderView.ResizeMode.Fixed))


class FuncWorker(QThread):
    done = Signal(object)
    failed = Signal(str)

    def __init__(self, fn, parent=None):
        super().__init__(parent)
        self._fn = fn

    def run(self) -> None:
        try:
            self.done.emit(self._fn())
        except Exception as exc:
            self.failed.emit(f"{type(exc).__name__}: {exc}")


def _read_text(path: Path) -> str:
    for enc in ("utf-8", "utf-8-sig", "gbk", "big5"):
        try:
            return path.read_text(encoding=enc)
        except Exception:
            continue
    return ""


def _human_size(num: float) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if num < 1024:
            return f"{num:.0f}{unit}"
        num /= 1024
    return f"{num:.1f}TB"


class MainWindow(QMainWindow):
    def __init__(self, cfg: dict, library: Library, plugins: PluginManager,
                 playback: Playback, downloads: DownloadManager):
        super().__init__()
        self.cfg = cfg
        self.library = library
        self.plugins = plugins
        self.playback = playback
        self.downloads = downloads

        self._workers: List[QThread] = []
        self._scan_worker: Optional[ScanWorker] = None
        self._page = 0
        self._muted = False
        self._volume_backup = float(cfg.get("volume", 0.65))
        self._dl_rows: dict[int, int] = {}

        self.setWindowTitle("音乐 · 桌面播放器")
        self.resize(1200, 880)
        self.setMinimumSize(1000, 640)

        self._build_ui()
        self._wire()
        self._refresh_providers()
        self._load_settings()
        self._refresh_local()

        self.playback.set_mode(cfg.get("play_mode", "list_loop"))
        self.player_bar.volume.setValue(int(self._volume_backup * 100))
        self.playback.set_volume(self._volume_backup)
        self.player_bar.set_mode(self.playback.mode)
        self.goto_page(0)

        # 第一次启动：曲库是空的就自动扫一遍已配置的目录
        if self.library.count() == 0:
            QTimer.singleShot(400, self._start_scan)

    # ================= UI 构建 =================
    def _build_ui(self) -> None:
        root = QWidget()
        root.setObjectName("Root")
        self.setCentralWidget(root)
        outer = QVBoxLayout(root)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        outer.addWidget(self._build_topbar())

        body = QWidget()
        body_layout = QHBoxLayout(body)
        body_layout.setContentsMargins(0, 0, 0, 0)
        body_layout.setSpacing(0)
        body_layout.addWidget(self._build_sidebar())

        self.stack = QStackedWidget()
        self.stack.addWidget(self._build_local_page())
        self.stack.addWidget(self._build_search_page())
        self.stack.addWidget(self._build_download_page())
        self.stack.addWidget(self._build_settings_page())
        body_layout.addWidget(self.stack, 1)

        self.lyric_panel = LyricPanel()
        self.lyric_panel.hide()
        body_layout.addWidget(self.lyric_panel)

        outer.addWidget(body, 1)

        self.player_bar = PlayerBar()
        outer.addWidget(self.player_bar)

    def _build_topbar(self) -> QWidget:
        bar = QFrame()
        bar.setObjectName("TopBar")
        bar.setFixedHeight(62)
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(20, 10, 20, 10)
        layout.setSpacing(12)

        brand = QLabel("音乐")
        brand.setObjectName("Brand")
        layout.addWidget(brand)
        tag = QLabel("DESK")
        tag.setObjectName("BrandSub")
        layout.addWidget(tag)
        layout.addSpacing(14)

        self.search_box = QLineEdit()
        self.search_box.setObjectName("SearchBox")
        self.search_box.setPlaceholderText("搜索歌曲、歌手或专辑，回车搜索")
        self.search_box.setClearButtonEnabled(True)
        self.search_box.addAction(icons.icon("search", SUB, 14), QLineEdit.ActionPosition.LeadingPosition)
        self.search_box.setMinimumWidth(260)
        layout.addWidget(self.search_box, 1)

        self.status_label = QLabel("")
        self.status_label.setObjectName("StatusLabel")
        layout.addWidget(self.status_label)

        source_tag = QLabel("音源")
        source_tag.setObjectName("Hint")
        layout.addWidget(source_tag)

        self.source_box = QComboBox()
        self.source_box.setMinimumWidth(150)
        self.source_box.setCursor(Qt.CursorShape.PointingHandCursor)
        layout.addWidget(self.source_box)
        return bar

    def _build_sidebar(self) -> QWidget:
        side = QWidget()
        side.setObjectName("Sidebar")
        side.setFixedWidth(176)
        layout = QVBoxLayout(side)
        layout.setContentsMargins(12, 18, 12, 16)
        layout.setSpacing(4)

        self.nav_buttons: List[NavButton] = []
        for index, (text, icon_name) in enumerate((
            ("本地音乐", "note"),
            ("在线搜索", "search"),
            ("下载管理", "download"),
            ("设置", "settings"),
        )):
            button = NavButton(text, icon_name)
            button.clicked.connect(lambda _=False, i=index: self.goto_page(i))
            layout.addWidget(button)
            self.nav_buttons.append(button)

        layout.addStretch(1)
        tip = QLabel("双击播放 · 右键更多\n空格键播放/暂停")
        tip.setObjectName("Hint")
        layout.addWidget(tip)
        return side

    def _build_local_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(16, 14, 16, 8)
        layout.setSpacing(10)

        head = QFrame()
        head.setObjectName("PageBar")
        row = QHBoxLayout(head)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(10)
        title = QLabel("本地音乐")
        title.setObjectName("SectionTitle")
        self.local_count = QLabel("0 首")
        self.local_count.setObjectName("Hint")
        row.addWidget(title)
        row.addWidget(self.local_count)
        row.addStretch(1)
        self.add_btn = QPushButton(" 添加文件夹")
        self.add_btn.setObjectName("GhostButton")
        self.add_btn.setIcon(icons.icon("folder", SUB, 14))
        self.scan_btn = QPushButton(" 扫描音乐库")
        self.scan_btn.setIcon(icons.icon("refresh", TEXT, 14))
        row.addWidget(self.add_btn)
        row.addWidget(self.scan_btn)
        layout.addWidget(head)

        self.local_model = TrackModel()
        self.local_table = self._make_table(self.local_model)
        layout.addWidget(self.local_table, 1)
        return page

    def _build_search_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(16, 14, 16, 8)
        layout.setSpacing(10)

        head = QFrame()
        head.setObjectName("PageBar")
        row = QHBoxLayout(head)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(10)
        title = QLabel("在线搜索")
        title.setObjectName("SectionTitle")
        row.addWidget(title)
        self.online_hint = QLabel("选择音源后搜索，右键可下载")
        self.online_hint.setObjectName("Hint")
        row.addWidget(self.online_hint)
        row.addStretch(1)
        layout.addWidget(head)

        self.online_model = TrackModel()
        self.online_table = self._make_table(self.online_model)
        layout.addWidget(self.online_table, 1)
        return page

    def _build_download_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(16, 14, 16, 8)
        layout.setSpacing(10)

        head = QFrame()
        head.setObjectName("PageBar")
        row = QHBoxLayout(head)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(10)
        title = QLabel("下载管理")
        title.setObjectName("SectionTitle")
        self.dl_hint = QLabel("")
        self.dl_hint.setObjectName("Hint")
        open_btn = QPushButton(" 打开目录")
        open_btn.setObjectName("GhostButton")
        open_btn.setIcon(icons.icon("folder", SUB, 14))
        open_btn.clicked.connect(self._open_download_dir)
        row.addWidget(title)
        row.addWidget(self.dl_hint)
        row.addStretch(1)
        row.addWidget(open_btn)
        layout.addWidget(head)

        self.dl_table = QTableWidget(0, 4)
        self.dl_table.setHorizontalHeaderLabels(["歌曲", "歌手", "状态", "进度"])
        self.dl_table.verticalHeader().setVisible(False)
        self.dl_table.setShowGrid(False)
        self.dl_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.dl_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        header = self.dl_table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Fixed)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Fixed)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.Fixed)
        self.dl_table.setColumnWidth(1, 150)
        self.dl_table.setColumnWidth(2, 110)
        self.dl_table.setColumnWidth(3, 140)
        self.dl_table.verticalHeader().setDefaultSectionSize(38)
        layout.addWidget(self.dl_table, 1)
        return page

    def _build_settings_page(self) -> QWidget:
        page = QWidget()
        outer = QVBoxLayout(page)
        outer.setContentsMargins(16, 14, 16, 14)
        outer.setSpacing(10)

        title = QLabel("设置")
        title.setObjectName("SectionTitle")
        head_row = QHBoxLayout()
        head_row.addWidget(title)
        head_row.addStretch(1)
        save_btn = QPushButton("保存设置")
        save_btn.clicked.connect(self._save_settings)
        head_row.addWidget(save_btn)
        outer.addLayout(head_row)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        inner = QWidget()
        layout = QVBoxLayout(inner)
        layout.setContentsMargins(0, 0, 8, 0)
        layout.setSpacing(10)

        # 音乐文件夹
        card, box = self._card("音乐文件夹", "扫描这些目录，把音频文件收进本地曲库")
        self.folder_list = QListWidget()
        self.folder_list.setObjectName("SettingsList")
        self.folder_list.setFixedHeight(68)
        box.addWidget(self.folder_list)
        btns = QHBoxLayout()
        add_folder = QPushButton(" 添加")
        add_folder.setIcon(icons.icon("plus", TEXT, 13))
        add_folder.clicked.connect(self._add_folder)
        del_folder = QPushButton(" 移除选中")
        del_folder.clicked.connect(self._remove_folder)
        btns.addWidget(add_folder)
        btns.addWidget(del_folder)
        btns.addStretch(1)
        box.addLayout(btns)
        layout.addWidget(card)

        # 下载目录
        card2, box2 = self._card("下载目录", "在线音源下载的文件会保存到这里")
        line = QHBoxLayout()
        self.download_dir_edit = QLineEdit()
        pick = QPushButton(" 选择")
        pick.clicked.connect(self._pick_download_dir)
        line.addWidget(self.download_dir_edit, 1)
        line.addWidget(pick)
        box2.addLayout(line)
        layout.addWidget(card2)

        # 音源插件
        card3, box3 = self._card(
            "音源插件",
            "粘一个 .js 链接就能加洛雪格式音源；JSON 描述适合普通接口；"
            "插件文件放 data/plugins，同名 id 覆盖内置")
        url_line = QHBoxLayout()
        self.update_url_edit = QLineEdit()
        self.update_url_edit.setPlaceholderText("插件更新清单地址（JSON），留空则不自动更新")
        check_btn = QPushButton(" 检查更新")
        check_btn.setIcon(icons.icon("download", TEXT, 13))
        check_btn.clicked.connect(self._check_updates)
        url_line.addWidget(self.update_url_edit, 1)
        url_line.addWidget(check_btn)
        box3.addLayout(url_line)

        op_line = QHBoxLayout()
        add_custom = QPushButton(" 添加自定义音源")
        add_custom.setIcon(icons.icon("plus", TEXT, 13))
        add_custom.clicked.connect(self._add_custom_source)
        add_lx = QPushButton(" 添加 JS 音源")
        add_lx.setIcon(icons.icon("plus", TEXT, 13))
        add_lx.clicked.connect(self._add_lx_source)
        edit_custom = QPushButton(" 编辑选中")
        edit_custom.clicked.connect(self._edit_custom_source)
        del_custom = QPushButton(" 删除选中")
        del_custom.clicked.connect(self._delete_custom_source)
        import_plugin = QPushButton(" 导入插件文件")
        import_plugin.setObjectName("GhostButton")
        import_plugin.clicked.connect(self._import_plugin)
        reload_btn = QPushButton(" 重新加载")
        reload_btn.setIcon(icons.icon("refresh", TEXT, 13))
        reload_btn.clicked.connect(self._reload_plugins)
        open_plugins = QPushButton(" 打开目录")
        open_plugins.setObjectName("GhostButton")
        open_plugins.clicked.connect(self._open_plugin_dir)
        op_line.addWidget(add_custom)
        op_line.addWidget(add_lx)
        op_line.addWidget(edit_custom)
        op_line.addWidget(del_custom)
        op_line.addWidget(import_plugin)
        op_line.addWidget(reload_btn)
        op_line.addWidget(open_plugins)
        op_line.addStretch(1)
        box3.addLayout(op_line)

        self.plugin_table = QTableWidget(0, 4)
        self.plugin_table.setHorizontalHeaderLabels(["ID", "名称", "版本", "来源"])
        self.plugin_table.verticalHeader().setVisible(False)
        self.plugin_table.setShowGrid(False)
        self.plugin_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.plugin_table.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows)
        self.plugin_table.setSelectionMode(
            QAbstractItemView.SelectionMode.SingleSelection)
        self.plugin_table.setFixedHeight(134)
        self.plugin_table.verticalHeader().setDefaultSectionSize(26)
        head = self.plugin_table.horizontalHeader()
        head.setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        head.setSectionResizeMode(1, QHeaderView.ResizeMode.Fixed)
        head.setSectionResizeMode(2, QHeaderView.ResizeMode.Fixed)
        head.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        self.plugin_table.setColumnWidth(0, 110)
        self.plugin_table.setColumnWidth(1, 200)
        self.plugin_table.setColumnWidth(2, 80)
        box3.addWidget(self.plugin_table)
        layout.addWidget(card3)

        layout.addStretch(1)

        scroll.setWidget(inner)
        outer.addWidget(scroll, 1)
        return page

    def _card(self, title: str, desc: str):
        card = QFrame()
        card.setObjectName("Card")
        box = QVBoxLayout(card)
        box.setContentsMargins(16, 12, 16, 12)
        box.setSpacing(6)
        head = QLabel(title)
        head.setObjectName("TrackTitle")
        box.addWidget(head)
        hint = QLabel(desc)
        hint.setObjectName("Hint")
        box.addWidget(hint)
        return card, box

    def _make_table(self, model: TrackModel) -> QTableView:
        table = QTableView()
        table.setModel(model)
        table.setShowGrid(False)
        table.setWordWrap(False)
        table.setAlternatingRowColors(False)
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        table.verticalHeader().setVisible(False)
        table.verticalHeader().setDefaultSectionSize(38)
        header = table.horizontalHeader()
        header.setHighlightSections(False)
        for column, width, mode in TABLE_COLUMNS:
            header.setSectionResizeMode(column, mode)
            if width:
                table.setColumnWidth(column, width)
        return table

    # ================= 信号连接 =================
    def _wire(self) -> None:
        self.source_box.currentIndexChanged.connect(self._on_source_changed)
        self.search_box.returnPressed.connect(self._do_search)
        self.search_box.textChanged.connect(self._on_search_text)

        self.local_table.doubleClicked.connect(lambda idx: self._play_row(self.local_model, idx.row()))
        self.online_table.doubleClicked.connect(lambda idx: self._play_row(self.online_model, idx.row()))
        self.local_table.customContextMenuRequested.connect(
            lambda pos: self._local_menu(pos))
        self.online_table.customContextMenuRequested.connect(
            lambda pos: self._online_menu(pos))

        self.scan_btn.clicked.connect(self._start_scan)
        self.add_btn.clicked.connect(self._add_folder)

        bar = self.player_bar
        bar.play_clicked.connect(self.playback.toggle)
        bar.prev_clicked.connect(self.playback.prev)
        bar.next_clicked.connect(self.playback.next)
        bar.seek_requested.connect(self.playback.seek)
        bar.volume_changed.connect(self._on_volume)
        bar.mode_clicked.connect(self._on_mode_clicked)
        bar.lyric_clicked.connect(self._toggle_lyric)
        bar.vol_btn.clicked.connect(self._toggle_mute)

        self.playback.track_changed.connect(self._on_track_changed)
        # 在线音源解析直链时才会拿到封面，这里单独刷新播放条，不动歌词与进度
        self.playback.cover_ready.connect(self.player_bar.set_track)
        self.playback.state_changed.connect(self.player_bar.set_state)
        self.playback.position_changed.connect(self._on_position)
        self.playback.duration_changed.connect(self.player_bar.set_duration)
        self.playback.mode_changed.connect(self._on_mode_changed)
        self.playback.error.connect(self._on_playback_error)

        self.downloads.task_added.connect(self._on_task_added)
        self.downloads.task_updated.connect(self._on_task_updated)
        self.downloads.file_ready.connect(self._on_file_ready)
        self.plugins.changed.connect(self._refresh_providers)

        shortcut = QShortcut(QKeySequence(Qt.Key.Key_Space), self)
        shortcut.activated.connect(self.playback.toggle)

    # ================= 页面切换 =================
    def goto_page(self, index: int) -> None:
        self._page = index
        self.stack.setCurrentIndex(index)
        for i, button in enumerate(self.nav_buttons):
            button.set_active(i == index)
        if index == 2:
            self.dl_hint.setText(f"共 {len(self.downloads.tasks)} 个任务")
        if index == 0 and not self.local_model.tracks():
            self._refresh_local()
        if index == 3:
            self._refresh_plugin_table()

    # ================= 音源 =================
    def _refresh_providers(self) -> None:
        self.source_box.blockSignals(True)
        self.source_box.clear()
        for provider in self.plugins.ordered():
            self.source_box.addItem(provider.name, provider.id)
        current = self.cfg.get("current_provider", "local")
        index = self.source_box.findData(current)
        self.source_box.setCurrentIndex(max(0, index))
        self.source_box.blockSignals(False)

        names = {p.id: p.name for p in self.plugins.ordered()}
        self.local_model.update_names(names)
        self.online_model.update_names(names)
        self._refresh_plugin_table()
        if self.plugins.errors:
            detail = "；".join(f"{name}: {msg}" for name, msg in self.plugins.errors)
            self.status_label.setText("插件加载异常：" + detail[:80])
        else:
            self.status_label.setText(f"{len(self.plugins.providers)} 个音源可用")

    def _current_provider(self):
        return self.plugins.get(self.source_box.currentData())

    def _on_source_changed(self, _index: int) -> None:
        pid = self.source_box.currentData()
        self.cfg["current_provider"] = pid
        save_config(self.cfg)
        provider = self.plugins.get(pid)
        if provider is None:
            return
        if pid == "local":
            self.online_hint.setText("本地音源不支持在线搜索，切到在线音源或直接浏览本地列表")
        else:
            self.online_hint.setText(f"在「{provider.name}」中搜索，右键可下载")
        if self._page == 1:
            if pid == "local":
                self.goto_page(0)
            else:
                self._do_search()

    # ================= 本地曲库 =================
    def _refresh_local(self, keyword: str = "") -> None:
        provider = self.plugins.get("local")
        tracks: List[Track] = provider.search(keyword, 1, 2000) if provider else []
        self.local_model.set_tracks(tracks)
        total = self.library.count()
        if keyword:
            self.local_count.setText(f"{len(tracks)} / {total} 首")
        else:
            self.local_count.setText(f"{total} 首")

    def _on_search_text(self, text: str) -> None:
        if self._page == 0:
            self._refresh_local(text.strip())

    def _start_scan(self) -> None:
        if self._scan_worker is not None and self._scan_worker.isRunning():
            return
        folders = [str(f) for f in self.cfg.get("music_folders", []) if Path(f).exists()]
        if not folders:
            QMessageBox.information(self, "提示", "还没有可扫描的音乐文件夹，请先在「设置」里添加。")
            return
        self.scan_btn.setEnabled(False)
        worker = ScanWorker(self.library, folders, self)
        worker.progress.connect(
            lambda cur, total, name: self.status_label.setText(f"扫描中 {cur}/{total} · {name[:18]}")
        )
        worker.done.connect(self._on_scan_done)
        self._scan_worker = worker
        worker.start()

    def _on_scan_done(self, added: int, total: int) -> None:
        self.scan_btn.setEnabled(True)
        self._refresh_local(self.search_box.text().strip() if self._page == 0 else "")
        self.status_label.setText(f"扫描完成：新增 {added} 首 / 共 {total} 个文件")

    # ================= 播放 =================
    def _play_row(self, model: TrackModel, row: int) -> None:
        tracks = model.tracks()
        if not tracks or row < 0:
            return
        self.playback.set_queue(tracks, row)

    def _on_track_changed(self, track: Optional[Track]) -> None:
        self.player_bar.set_track(track)
        self.player_bar.set_duration(0)
        self.player_bar.set_position(0)
        self.lyric_panel.clear()
        if track is not None:
            self._load_lyric(track)
            self.status_label.setText(f"正在播放 · {track.title}")

    def _on_position(self, ms: int) -> None:
        self.player_bar.set_position(ms)
        if not self.lyric_panel.isHidden():
            self.lyric_panel.sync(ms)

    def _on_volume(self, value: float) -> None:
        if value > 0:
            self._muted = False
            self._volume_backup = value
            self.player_bar.set_muted(False)
            self.cfg["volume"] = value
            save_config(self.cfg)
        self.playback.set_volume(value)

    def _toggle_mute(self) -> None:
        if self._muted:
            self._muted = False
            self.player_bar.volume.setValue(int(self._volume_backup * 100))
            self.player_bar.set_muted(False)
        else:
            self._muted = True
            self.player_bar.volume.setValue(0)
            self.player_bar.set_muted(True)

    def _on_mode_clicked(self) -> None:
        self.playback.cycle_mode()

    def _on_mode_changed(self, mode: str) -> None:
        self.player_bar.set_mode(mode)
        self.cfg["play_mode"] = mode
        save_config(self.cfg)
        self.status_label.setText(f"播放模式：{MODE_LABEL.get(mode, mode)}")

    def _toggle_lyric(self) -> None:
        show = self.player_bar.lyric_btn.isChecked()
        self.lyric_panel.setVisible(show)
        if show and self.playback.current is not None:
            self.lyric_panel.sync(self.playback.position())

    def _load_lyric(self, track: Track) -> None:
        path = track.extra.get("path") or (track.url if not track.url.startswith("http") else "")
        if path:
            lrc = Path(path).with_suffix(".lrc")
            if lrc.exists():
                self.lyric_panel.set_lyrics(_read_text(lrc))
                return
        provider = self.plugins.get(track.provider_id)
        if provider is not None and "lyric" in getattr(provider, "supports", ()):
            self._run_async(lambda: provider.lyric(track),
                            on_done=self.lyric_panel.set_lyrics,
                            on_fail=lambda _m: self.lyric_panel.clear("歌词加载失败"))
        else:
            self.lyric_panel.clear()

    def _on_playback_error(self, message: str) -> None:
        self.status_label.setText(message)

    # ================= 搜索 =================
    def _do_search(self) -> None:
        keyword = self.search_box.text().strip()
        provider = self._current_provider()
        if provider is None:
            return
        if provider.id == "local":
            self.goto_page(0)
            self._refresh_local(keyword)
            return
        self.goto_page(1)
        self.online_hint.setText(f"正在「{provider.name}」中搜索…")
        self.online_model.set_tracks([])
        self._run_async(lambda: provider.search(keyword, 1, 40),
                        on_done=self._on_search_done,
                        on_fail=self._on_search_fail)

    def _on_search_done(self, tracks) -> None:
        rows = list(tracks or [])
        self.online_model.set_tracks(rows)
        if rows:
            self.online_hint.setText(f"找到 {len(rows)} 首，双击播放，右键下载")
        else:
            self.online_hint.setText("没有结果：换个关键字，或换一个音源")

    def _on_search_fail(self, message: str) -> None:
        self.online_hint.setText(f"搜索失败：{message}")

    # ================= 右键菜单 =================
    def _local_menu(self, pos) -> None:
        row = self.local_table.rowAt(pos.y())
        track = self.local_model.track_at(row)
        if track is None:
            return
        menu = QMenu(self)
        play = QAction("播放", self)
        play.triggered.connect(lambda: self._play_row(self.local_model, row))
        show = QAction("在文件夹中显示", self)
        show.triggered.connect(lambda: self._reveal_file(track))
        menu.addAction(play)
        menu.addAction(show)
        menu.exec(self.local_table.viewport().mapToGlobal(pos))

    def _online_menu(self, pos) -> None:
        row = self.online_table.rowAt(pos.y())
        track = self.online_model.track_at(row)
        if track is None:
            return
        provider = self.plugins.get(track.provider_id)
        can_download = bool(provider and "download" in getattr(provider, "supports", ()))
        menu = QMenu(self)
        play = QAction("播放", self)
        play.triggered.connect(lambda: self._play_row(self.online_model, row))
        menu.addAction(play)
        if can_download:
            download = QAction("下载到本地", self)
            download.triggered.connect(lambda: self._download(track))
            menu.addAction(download)
        else:
            note = QAction("该音源不支持下载（如直播流）", self)
            note.setEnabled(False)
            menu.addAction(note)
        menu.exec(self.online_table.viewport().mapToGlobal(pos))

    def _reveal_file(self, track: Track) -> None:
        path = track.extra.get("path") or track.url
        if path and Path(path).exists():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(path).parent)))

    # ================= 下载 =================
    def _download(self, track: Track) -> None:
        provider = self.plugins.get(track.provider_id)
        self.downloads.enqueue(track, provider)
        self.goto_page(2)
        self.dl_hint.setText(f"共 {len(self.downloads.tasks)} 个任务")

    def _on_task_added(self, tid: int) -> None:
        task = self.downloads.tasks.get(tid)
        if not task:
            return
        row = self.dl_table.rowCount()
        self.dl_table.insertRow(row)
        self._dl_rows[tid] = row
        self.dl_table.setItem(row, 0, QTableWidgetItem(task["title"]))
        self.dl_table.setItem(row, 1, QTableWidgetItem(task["artist"] or "—"))
        self.dl_table.setItem(row, 2, QTableWidgetItem(task["status"]))
        self.dl_table.setItem(row, 3, QTableWidgetItem("0%"))
        self.dl_table.scrollToBottom()

    def _on_task_updated(self, tid: int) -> None:
        task = self.downloads.tasks.get(tid)
        row = self._dl_rows.get(tid)
        if not task or row is None or row >= self.dl_table.rowCount():
            return
        status = task["status"]
        if task.get("error"):
            status = f"失败：{task['error'][:40]}"
        self.dl_table.item(row, 2).setText(status)
        speed = task.get("speed") or 0
        text = f"{task['progress']:.0f}%"
        if speed > 0:
            text += f"  {_human_size(speed)}/s"
        self.dl_table.item(row, 3).setText(text)
        if self._page == 2:
            self.dl_hint.setText(f"共 {len(self.downloads.tasks)} 个任务")

    def _on_file_ready(self, path: str) -> None:
        try:
            self.library.upsert(Path(path))
        except Exception:
            pass
        self._refresh_local(self.search_box.text().strip() if self._page == 0 else "")
        self.status_label.setText(f"下载完成：{Path(path).name}")

    def _open_download_dir(self) -> None:
        target = Path(self.cfg.get("download_dir", ""))
        target.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(target)))

    # ================= 设置 =================
    def _load_settings(self) -> None:
        self.folder_list.clear()
        for folder in self.cfg.get("music_folders", []):
            self.folder_list.addItem(str(folder))
        self.download_dir_edit.setText(str(self.cfg.get("download_dir", "")))
        self.update_url_edit.setText(str(self.cfg.get("plugin_update_url", "")))
        self._refresh_plugin_table()

    def _refresh_plugin_table(self) -> None:
        if not hasattr(self, "plugin_table"):
            return
        rows = self.plugins.info()
        self.plugin_table.setRowCount(len(rows))
        for i, info in enumerate(rows):
            self.plugin_table.setItem(i, 0, QTableWidgetItem(info["id"]))
            self.plugin_table.setItem(i, 1, QTableWidgetItem(info["name"]))
            self.plugin_table.setItem(i, 2, QTableWidgetItem(info["version"]))
            kind = info.get("kind", "builtin")
            src = {"custom": "自定义（JSON 可编辑）",
                   "lx": "JS 脚本（可更新）",
                   "plugin": "data/plugins（可更新）"}.get(kind, "内置")
            self.plugin_table.setItem(i, 3, QTableWidgetItem(src))
        # 高度跟着插件数量走，以后再加音源也不会被裁掉
        head_h = max(30, self.plugin_table.horizontalHeader().height())
        row_h = self.plugin_table.verticalHeader().defaultSectionSize()
        self.plugin_table.setFixedHeight(head_h + max(1, len(rows)) * row_h + 6)

    def _add_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "选择音乐文件夹", str(Path.home()))
        if not folder:
            return
        existing = {self.folder_list.item(i).text() for i in range(self.folder_list.count())}
        if folder not in existing:
            self.folder_list.addItem(folder)
        if self._page != 3:
            self.cfg.setdefault("music_folders", [])
            if folder not in self.cfg["music_folders"]:
                self.cfg["music_folders"].append(folder)
                save_config(self.cfg)
                self._start_scan()

    def _remove_folder(self) -> None:
        row = self.folder_list.currentRow()
        if row >= 0:
            self.folder_list.takeItem(row)

    def _pick_download_dir(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "选择下载目录",
                                                  self.download_dir_edit.text() or str(Path.home()))
        if folder:
            self.download_dir_edit.setText(folder)

    def _save_settings(self) -> None:
        folders = [self.folder_list.item(i).text() for i in range(self.folder_list.count())]
        self.cfg["music_folders"] = folders
        self.cfg["download_dir"] = self.download_dir_edit.text().strip()
        self.cfg["plugin_update_url"] = self.update_url_edit.text().strip()
        save_config(self.cfg)

        if self.cfg["download_dir"]:
            Path(self.cfg["download_dir"]).mkdir(parents=True, exist_ok=True)
            self.downloads.download_dir = Path(self.cfg["download_dir"])
        self.status_label.setText("设置已保存")
        QMessageBox.information(self, "完成", "设置已保存。")

    def _reload_plugins(self) -> None:
        self.plugins.load_all()
        self._refresh_providers()
        errors = self.plugins.errors
        if errors:
            QMessageBox.warning(self, "部分插件加载失败",
                                "\n".join(f"{n}: {m}" for n, m in errors))
        else:
            QMessageBox.information(self, "完成", f"已加载 {len(self.plugins.providers)} 个音源。")

    def _check_updates(self) -> None:
        url = self.update_url_edit.text().strip()
        if not url:
            QMessageBox.information(
                self, "未配置更新源",
                "在「音源插件」里填入更新清单地址后再试。\n\n"
                "清单格式示例：\n"
                '{"plugins": [{"id": "mysource", "version": "1.0.1", '
                '"url": "https://example.com/mysource.py"}]}')
            return
        self.status_label.setText("正在检查音源插件更新…")
        manager = self.plugins

        def job():
            return manager.check_updates(url)

        def done(result):
            updated, errors = result
            self._refresh_providers()
            if updated:
                QMessageBox.information(self, "更新完成", "已更新：\n" + "\n".join(updated))
            elif errors:
                QMessageBox.warning(self, "更新失败", "\n".join(errors))
            else:
                QMessageBox.information(self, "已是最新", "所有音源插件都是最新版本。")

        self._run_async(job, on_done=done, on_fail=lambda m: QMessageBox.warning(self, "更新失败", m))

    def _open_plugin_dir(self) -> None:
        PLUGIN_DIR.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(PLUGIN_DIR)))

    # ---------- 自定义音源 ----------
    def _selected_plugin_row(self) -> Optional[dict]:
        row = self.plugin_table.currentRow()
        rows = self.plugins.info()
        if 0 <= row < len(rows):
            return rows[row]
        return None

    def _add_custom_source(self) -> None:
        dialog = CustomSourceDialog(self)
        if dialog.exec() != CustomSourceDialog.DialogCode.Accepted:
            return
        spec = dialog.result_spec()
        path = save_spec(CUSTOM_SOURCE_DIR, spec)
        self.plugins.load_all()
        self._refresh_providers()
        self.status_label.setText(f"已添加自定义音源：{spec.get('name') or spec['id']}")
        self.source_box.setCurrentIndex(self.source_box.findData(spec["id"]))
        QMessageBox.information(
            self, "已添加",
            f"「{spec.get('name') or spec['id']}」已启用，顶部音源下拉可以直接切换。\n\n"
            f"配置文件：{path}")

    # ---------- JS 脚本音源 ----------
    def _add_lx_source(self) -> None:
        dialog = LxSourceDialog(self)
        if dialog.exec() != LxSourceDialog.DialogCode.Accepted:
            return
        spec = dialog.result_spec()
        try:
            path = save_lx_spec(LX_SOURCE_DIR, spec)
        except Exception as exc:
            QMessageBox.warning(self, "保存失败", f"{type(exc).__name__}: {exc}")
            return
        self.plugins.load_all()
        self._refresh_providers()
        self.status_label.setText(f"已添加 JS 音源：{spec.get('name') or spec['id']}")
        self.source_box.setCurrentIndex(self.source_box.findData(spec["id"]))
        QMessageBox.information(
            self, "已添加",
            f"「{spec.get('name') or spec['id']}」已启用，顶部音源下拉可以直接切换。\n\n"
            f"配置文件：{path}\n脚本已缓存到本地，断网也能加载。")

    def _edit_lx_source(self, info: dict) -> None:
        provider = self.plugins.get(info["id"])
        spec = dict(getattr(provider, "spec", None) or {})
        dialog = LxSourceDialog(self, spec)
        if dialog.exec() != LxSourceDialog.DialogCode.Accepted:
            return
        new_spec = dialog.result_spec()
        try:
            save_lx_spec(LX_SOURCE_DIR, new_spec, old_id=dialog.result_old_id())
        except Exception as exc:
            QMessageBox.warning(self, "保存失败", f"{type(exc).__name__}: {exc}")
            return
        self.plugins.load_all()
        self._refresh_providers()
        self.status_label.setText(f"已更新 JS 音源：{new_spec.get('name') or new_spec['id']}")

    def _edit_custom_source(self) -> None:
        info = self._selected_plugin_row()
        if info is None:
            QMessageBox.information(self, "先选一个音源", "在上面的表格里点一行，再点编辑。")
            return
        if info.get("kind") == "lx":
            return self._edit_lx_source(info)
        if not info.get("editable"):
            QMessageBox.information(
                self, "只能编辑自定义音源",
                "内置音源和 .py 插件请直接改源文件：\n" + (info.get("file") or ""))
            return
        provider = self.plugins.get(info["id"])
        spec = dict(getattr(provider, "spec", None) or {})
        dialog = CustomSourceDialog(self, spec)
        if dialog.exec() != CustomSourceDialog.DialogCode.Accepted:
            return
        new_spec = dialog.result_spec()
        save_spec(CUSTOM_SOURCE_DIR, new_spec, old_id=dialog.result_old_id())
        self.plugins.load_all()
        self._refresh_providers()
        self.status_label.setText(f"已更新自定义音源：{new_spec.get('name') or new_spec['id']}")

    def _delete_custom_source(self) -> None:
        info = self._selected_plugin_row()
        if info is None:
            QMessageBox.information(self, "先选一个音源", "在上面的表格里点一行，再点删除。")
            return
        if not info.get("editable"):
            QMessageBox.information(
                self, "只能删除自定义音源",
                "内置音源和 .py 插件请在文件管理器里删除对应文件。")
            return
        name = info.get("name") or info["id"]
        if QMessageBox.question(
            self, "删除自定义音源",
            f"确定删除「{name}」吗？\n它的配置文件会被删掉，随时可以重新添加。",
        ) != QMessageBox.StandardButton.Yes:
            return
        path = Path(info.get("file") or "")
        try:
            if path.exists():
                path.unlink()
        except Exception as exc:
            QMessageBox.warning(self, "删除失败", f"{type(exc).__name__}: {exc}")
            return
        if self.cfg.get("current_provider") == info["id"]:
            self.cfg["current_provider"] = "local"
            save_config(self.cfg)
        self.plugins.load_all()
        self._refresh_providers()
        self.status_label.setText(f"已删除自定义音源：{name}")

    def _import_plugin(self) -> None:
        files, _ = QFileDialog.getOpenFileNames(
            self, "导入音源插件（.py，可多选）", str(Path.home()),
            "Python 插件 (*.py)")
        if not files:
            return
        PLUGIN_DIR.mkdir(parents=True, exist_ok=True)
        copied = []
        for src in files:
            src_path = Path(src)
            target = PLUGIN_DIR / src_path.name
            try:
                target.write_bytes(src_path.read_bytes())
                copied.append(target.name)
            except Exception as exc:
                QMessageBox.warning(self, "导入失败", f"{src_path.name}: {exc}")
        self.plugins.load_all()
        self._refresh_providers()
        if copied:
            QMessageBox.information(
                self, "已导入",
                "已复制到 data/plugins 并加载：\n" + "\n".join(copied))
        errors = self.plugins.errors
        if errors:
            QMessageBox.warning(self, "部分插件加载失败",
                                "\n".join(f"{n}: {m}" for n, m in errors))

    # ================= 工具 =================
    def _run_async(self, fn, on_done=None, on_fail=None) -> FuncWorker:
        worker = FuncWorker(fn, self)
        if on_done is not None:
            worker.done.connect(on_done)
        if on_fail is not None:
            worker.failed.connect(on_fail)
        worker.finished.connect(self._forget_worker)
        self._workers.append(worker)
        worker.start()
        return worker

    def _forget_worker(self) -> None:
        sender = self.sender()
        if sender in self._workers:
            self._workers.remove(sender)
        if sender is not None:
            sender.deleteLater()

    def closeEvent(self, event) -> None:
        try:
            if self._scan_worker is not None and self._scan_worker.isRunning():
                self._scan_worker.wait(2000)
            for worker in list(self._workers):
                if worker.isRunning():
                    worker.wait(3000)
            self.playback.stop()
            self.downloads.shutdown()
            save_config(self.cfg)
        except Exception:
            pass
        super().closeEvent(event)
