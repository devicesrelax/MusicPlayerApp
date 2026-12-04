"""Main application window for FoobarLite (foobar2000-inspired layout)."""

from __future__ import annotations

import os
import random
import subprocess
from pathlib import Path
from typing import Optional

from PySide6.QtCore import QSize, QStandardPaths, Qt, QThread, QTimer, Signal
from PySide6.QtGui import (
    QAction,
    QActionGroup,
    QCloseEvent,
    QKeySequence,
    QPainter,
    QPainterPath,
    QPixmap,
    QShortcut,
)
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QSlider,
    QSplitter,
    QStatusBar,
    QTabBar,
    QToolBar,
    QVBoxLayout,
    QWidget,
)

from src.audio_engine import AudioEngine, PlaybackState
from src.metadata import extract_cover_art_for_track
from src.models import (
    SUPPORTED_EXTENSIONS,
    PlaybackOrder,
    PlaylistData,
    TrackInfo,
    format_duration,
)
from src.playlist_io import (
    export_m3u,
    import_m3u,
    load_session,
    read_tracks_for_path,
    save_session,
    scan_paths,
)
from src.ui.icons import (
    create_app_icon,
    create_default_cover_pixmap,
    icon_add_playlist,
    icon_folder,
    icon_music_file,
    icon_next,
    icon_pause,
    icon_play,
    icon_previous,
    icon_stop,
    icon_volume,
)
from src.ui.playlist_table import PlaylistTableWidget

LIGHT_STYLESHEET = """
QMainWindow, QWidget {
    background-color: #f3f3f3;
    color: #1e1e1e;
    font-family: "Segoe UI";
    font-size: 9pt;
}
QToolBar {
    background-color: #eaeaea;
    border-bottom: 1px solid #d0d0d0;
    spacing: 4px;
    padding: 4px;
}
QToolBar QLabel, QToolBar QSlider {
    background: transparent;
}
QTableWidget {
    background-color: #ffffff;
    alternate-background-color: #f7f9fc;
    color: #1e1e1e;
    selection-background-color: #cce4ff;
    selection-color: #000000;
    border: 1px solid #cccccc;
}
QHeaderView::section {
    background-color: #e8e8e8;
    color: #222222;
    padding: 4px 6px;
    border: none;
    border-right: 1px solid #d0d0d0;
    border-bottom: 1px solid #c4c4c4;
}
QHeaderView::section:hover {
    background-color: #dce4f0;
}
QTabBar::tab {
    background: #e1e1e1;
    border: 1px solid #c8c8c8;
    border-bottom: none;
    padding: 4px 10px;
    margin-right: 2px;
}
QTabBar::tab:selected {
    background: #ffffff;
    font-weight: bold;
}
QLineEdit, QComboBox {
    background: #ffffff;
    border: 1px solid #bfbfbf;
    padding: 3px 6px;
    border-radius: 4px;
}
QPushButton {
    background: #e6e6e6;
    border: 1px solid #bdbdbd;
    padding: 4px 10px;
    border-radius: 4px;
}
QPushButton:hover {
    background: #dcdcdc;
}
QPushButton#iconBtn {
    background: transparent;
    border: 1px solid transparent;
    padding: 2px;
    border-radius: 7px;
}
QPushButton#iconBtn:hover {
    background: rgba(59, 130, 246, 0.14);
    border: 1px solid rgba(59, 130, 246, 0.30);
}
QPushButton#iconBtn:pressed {
    background: rgba(59, 130, 246, 0.24);
}
QStatusBar {
    background: #eaeaea;
    border-top: 1px solid #d0d0d0;
}
"""

DARK_STYLESHEET = """
QMainWindow, QWidget {
    background-color: #1f2228;
    color: #e2e5ea;
    font-family: "Segoe UI";
    font-size: 9pt;
}
QMenuBar, QMenu {
    background-color: #252930;
    color: #e2e5ea;
}
QMenu::item:selected {
    background-color: #3a5170;
}
QToolBar {
    background-color: #252930;
    border-bottom: 1px solid #353a44;
    spacing: 4px;
    padding: 4px;
}
QToolBar QLabel, QToolBar QSlider {
    background: transparent;
}
QTableWidget {
    background-color: #191b20;
    alternate-background-color: #20232a;
    color: #e2e5ea;
    selection-background-color: #2f4b6e;
    selection-color: #ffffff;
    border: 1px solid #353a44;
}
QHeaderView::section {
    background-color: #2a2e37;
    color: #d6dbe2;
    padding: 4px 6px;
    border: none;
    border-right: 1px solid #383d47;
    border-bottom: 1px solid #383d47;
}
QHeaderView::section:hover {
    background-color: #343b48;
}
QTabBar::tab {
    background: #282c34;
    color: #b7bec9;
    border: 1px solid #383d47;
    border-bottom: none;
    padding: 4px 10px;
    margin-right: 2px;
}
QTabBar::tab:selected {
    background: #191b20;
    color: #ffffff;
    font-weight: bold;
}
QLineEdit, QComboBox {
    background: #191b20;
    color: #e2e5ea;
    border: 1px solid #3d4350;
    padding: 3px 6px;
    border-radius: 4px;
}
QPushButton {
    background: #2f343f;
    color: #e2e5ea;
    border: 1px solid #454c5a;
    padding: 4px 10px;
    border-radius: 4px;
}
QPushButton:hover {
    background: #3a404e;
}
QPushButton#iconBtn {
    background: transparent;
    border: 1px solid transparent;
    padding: 2px;
    border-radius: 7px;
}
QPushButton#iconBtn:hover {
    background: rgba(96, 165, 250, 0.16);
    border: 1px solid rgba(96, 165, 250, 0.34);
}
QPushButton#iconBtn:pressed {
    background: rgba(96, 165, 250, 0.28);
}
QStatusBar {
    background: #252930;
    border-top: 1px solid #353a44;
}
"""


class TrackImportWorker(QThread):
    """Background worker to scan folders and extract audio tags without blocking UI."""

    finished_batch = Signal(int, list, bool)  # (playlist_index, list[TrackInfo], play_first)

    def __init__(self, playlist_index: int, paths: list[str], play_first: bool = False) -> None:
        super().__init__()
        self._playlist_index = playlist_index
        self._paths = paths
        self._play_first = play_first

    def run(self) -> None:
        files = scan_paths(self._paths)
        tracks: list[TrackInfo] = []
        for f in files:
            tracks.extend(read_tracks_for_path(f))
        self.finished_batch.emit(self._playlist_index, tracks, self._play_first)


class MainWindow(QMainWindow):
    """Main foobar2000-style music player window."""

    _sig_track_finished = Signal()
    _sig_engine_error = Signal(str)

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("FoobarLite")
        self.setWindowIcon(create_app_icon())
        self.resize(1020, 640)
        self.setMinimumSize(760, 460)

        # Pre-render 3D icons
        self._icon_play = icon_play()
        self._icon_pause = icon_pause()
        self._icon_stop = icon_stop()
        self._icon_prev = icon_previous()
        self._icon_next = icon_next()
        self._icon_vol_on = icon_volume(muted=False)
        self._icon_vol_mute = icon_volume(muted=True)
        self._icon_add_pl = icon_add_playlist()
        self._icon_folder = icon_folder()
        self._icon_music = icon_music_file()
        self._default_cover = create_default_cover_pixmap(200)

        self._playlists: list[PlaylistData] = [PlaylistData(name="Default")]
        self._active_tab_index = 0
        self._playing_playlist_index = 0
        self._playback_order = PlaybackOrder.DEFAULT
        self._shuffle_history: list[int] = []
        self._dark_theme = False
        self._seeking_with_slider = False
        self._workers: list[TrackImportWorker] = []

        self._engine = AudioEngine(
            on_track_finished=self._sig_track_finished.emit,
            on_error=self._sig_engine_error.emit,
        )

        self._sig_track_finished.connect(self._on_track_finished, Qt.ConnectionType.QueuedConnection)
        self._sig_engine_error.connect(self._on_engine_error, Qt.ConnectionType.QueuedConnection)

        self._build_ui()
        self._build_menus()
        self._build_shortcuts()
        self._load_persisted_session()
        self._apply_theme()
        self._refresh_tabs()
        self._refresh_table()
        self._update_status_summary()

        self._ui_timer = QTimer(self)
        self._ui_timer.setInterval(200)
        self._ui_timer.timeout.connect(self._on_timer_tick)
        self._ui_timer.start()

    @property
    def _session_path(self) -> Path:
        base = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppDataLocation)
        return Path(base or str(Path.home())) / "FoobarLite" / "session.json"

    def _active_playlist(self) -> PlaylistData:
        idx = max(0, min(self._active_tab_index, len(self._playlists) - 1))
        return self._playlists[idx]

    def _playing_playlist(self) -> PlaylistData:
        idx = max(0, min(self._playing_playlist_index, len(self._playlists) - 1))
        return self._playlists[idx]

    def _build_ui(self) -> None:
        # Top control toolbar
        toolbar = QToolBar("Playback Controls", self)
        toolbar.setMovable(False)
        self.addToolBar(Qt.ToolBarArea.TopToolBarArea, toolbar)

        self._btn_prev = QPushButton()
        self._btn_prev.setObjectName("iconBtn")
        self._btn_prev.setIcon(self._icon_prev)
        self._btn_prev.setIconSize(QSize(28, 28))
        self._btn_prev.setFixedSize(36, 36)
        self._btn_prev.setToolTip("Previous Track (Ctrl+Left)")
        self._btn_prev.clicked.connect(self.play_previous)

        self._btn_play_pause = QPushButton()
        self._btn_play_pause.setObjectName("iconBtn")
        self._btn_play_pause.setIcon(self._icon_play)
        self._btn_play_pause.setIconSize(QSize(32, 32))
        self._btn_play_pause.setFixedSize(40, 38)
        self._btn_play_pause.setToolTip("Play / Pause (Space)")
        self._btn_play_pause.clicked.connect(self.toggle_play_pause)

        self._btn_stop = QPushButton()
        self._btn_stop.setObjectName("iconBtn")
        self._btn_stop.setIcon(self._icon_stop)
        self._btn_stop.setIconSize(QSize(28, 28))
        self._btn_stop.setFixedSize(36, 36)
        self._btn_stop.setToolTip("Stop")
        self._btn_stop.clicked.connect(self.stop_playback)

        self._btn_next = QPushButton()
        self._btn_next.setObjectName("iconBtn")
        self._btn_next.setIcon(self._icon_next)
        self._btn_next.setIconSize(QSize(28, 28))
        self._btn_next.setFixedSize(36, 36)
        self._btn_next.setToolTip("Next Track (Ctrl+Right)")
        self._btn_next.clicked.connect(self.play_next)

        toolbar.addWidget(self._btn_prev)
        toolbar.addWidget(self._btn_play_pause)
        toolbar.addWidget(self._btn_stop)
        toolbar.addWidget(self._btn_next)
        toolbar.addSeparator()

        self._lbl_elapsed = QLabel("0:00")
        self._lbl_elapsed.setMinimumWidth(42)
        self._lbl_elapsed.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

        self._seek_slider = QSlider(Qt.Orientation.Horizontal)
        self._seek_slider.setRange(0, 1000)
        self._seek_slider.setMinimumWidth(180)
        self._seek_slider.sliderPressed.connect(self._on_seek_pressed)
        self._seek_slider.sliderReleased.connect(self._on_seek_released)
        self._seek_slider.sliderMoved.connect(self._on_seek_moved)

        self._lbl_total = QLabel("0:00")
        self._lbl_total.setMinimumWidth(42)

        toolbar.addWidget(self._lbl_elapsed)
        toolbar.addWidget(self._seek_slider)
        toolbar.addWidget(self._lbl_total)
        toolbar.addSeparator()

        self._btn_mute = QPushButton()
        self._btn_mute.setObjectName("iconBtn")
        self._btn_mute.setIcon(self._icon_vol_on)
        self._btn_mute.setIconSize(QSize(26, 26))
        self._btn_mute.setFixedSize(34, 34)
        self._btn_mute.setToolTip("Mute / Unmute")
        self._btn_mute.clicked.connect(self.toggle_mute)

        self._vol_slider = QSlider(Qt.Orientation.Horizontal)
        self._vol_slider.setRange(0, 100)
        self._vol_slider.setValue(80)
        self._vol_slider.setFixedWidth(96)
        self._vol_slider.valueChanged.connect(self._on_volume_changed)

        self._lbl_vol = QLabel("80%")
        self._lbl_vol.setFixedWidth(34)

        toolbar.addWidget(self._btn_mute)
        toolbar.addWidget(self._vol_slider)
        toolbar.addWidget(self._lbl_vol)
        toolbar.addSeparator()

        self._order_combo = QComboBox()
        for order in PlaybackOrder:
            self._order_combo.addItem(order.value, order.value)
        self._order_combo.currentIndexChanged.connect(self._on_order_combo_changed)
        toolbar.addWidget(self._order_combo)

        self._filter_edit = QLineEdit()
        self._filter_edit.setPlaceholderText("Filter playlist (Ctrl+F)...")
        self._filter_edit.setClearButtonEnabled(True)
        self._filter_edit.setMaximumWidth(210)
        self._filter_edit.textChanged.connect(self._on_filter_changed)
        toolbar.addWidget(self._filter_edit)

        # Central Splitter (Left info sidebar + Right playlist view)
        splitter = QSplitter(Qt.Orientation.Horizontal, self)
        self.setCentralWidget(splitter)

        # Sidebar
        self._sidebar = QWidget()
        self._sidebar.setMinimumWidth(190)
        self._sidebar.setMaximumWidth(320)
        side_layout = QVBoxLayout(self._sidebar)
        side_layout.setContentsMargins(8, 8, 6, 8)
        side_layout.setSpacing(8)

        self._cover_label = QLabel()
        self._cover_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._cover_label.setFixedSize(200, 200)
        self._cover_label.setPixmap(self._default_cover)
        side_layout.addWidget(self._cover_label, alignment=Qt.AlignmentFlag.AlignHCenter)

        self._now_title = QLabel("Stopped")
        self._now_title.setWordWrap(True)
        self._now_title.setStyleSheet("font-weight: bold; font-size: 10pt;")
        self._now_artist = QLabel("")
        self._now_artist.setWordWrap(True)
        self._now_album = QLabel("")
        self._now_album.setWordWrap(True)

        side_layout.addWidget(self._now_title)
        side_layout.addWidget(self._now_artist)
        side_layout.addWidget(self._now_album)

        sep = QFrame()
        sep.setFrameShape(QFrame.Shape.HLine)
        side_layout.addWidget(sep)

        prop_header = QLabel("Audio Properties")
        prop_header.setStyleSheet("font-weight: bold;")
        side_layout.addWidget(prop_header)

        self._props_label = QLabel("No track loaded.")
        self._props_label.setWordWrap(True)
        self._props_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        side_layout.addWidget(self._props_label)
        side_layout.addStretch(1)

        # Right area: tab bar + playlist table
        right_panel = QWidget()
        right_layout = QVBoxLayout(right_panel)
        right_layout.setContentsMargins(0, 6, 8, 6)
        right_layout.setSpacing(0)

        tab_row = QHBoxLayout()
        tab_row.setContentsMargins(0, 0, 0, 0)
        tab_row.setSpacing(4)

        self._tab_bar = QTabBar()
        self._tab_bar.setExpanding(False)
        self._tab_bar.setTabsClosable(True)
        self._tab_bar.currentChanged.connect(self._on_tab_changed)
        self._tab_bar.tabCloseRequested.connect(self._close_playlist_tab)
        self._tab_bar.tabBarDoubleClicked.connect(self._rename_playlist_tab)

        btn_new_tab = QPushButton()
        btn_new_tab.setObjectName("iconBtn")
        btn_new_tab.setIcon(self._icon_add_pl)
        btn_new_tab.setIconSize(QSize(22, 22))
        btn_new_tab.setFixedSize(28, 28)
        btn_new_tab.setToolTip("New Playlist (Ctrl+T)")
        btn_new_tab.clicked.connect(self.create_playlist_tab)

        tab_row.addWidget(self._tab_bar)
        tab_row.addWidget(btn_new_tab)
        tab_row.addStretch(1)
        right_layout.addLayout(tab_row)

        self._table = PlaylistTableWidget(self)
        self._table.paths_dropped.connect(self._on_paths_dropped)
        self._table.play_requested.connect(self._play_row_in_active_tab)
        self._table.remove_requested.connect(self._remove_rows_in_active_tab)
        self._table.move_requested.connect(self._move_row_in_active_tab)
        self._table.clear_requested.connect(self._clear_active_playlist)
        self._table.open_folder_requested.connect(self._open_track_folder)
        right_layout.addWidget(self._table, stretch=1)

        splitter.addWidget(self._sidebar)
        splitter.addWidget(right_panel)
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([225, 795])

        # Status bar
        self._status_bar = QStatusBar(self)
        self.setStatusBar(self._status_bar)
        self._status_left = QLabel("Ready")
        self._status_right = QLabel("0 tracks | 0:00")
        self._status_bar.addWidget(self._status_left, stretch=1)
        self._status_bar.addPermanentWidget(self._status_right)

    def _build_menus(self) -> None:
        menu_bar = self.menuBar()

        # File menu
        file_menu = menu_bar.addMenu("&File")
        act_open = QAction(self._icon_music, "&Open Audio File(s)...", self)
        act_open.setShortcut(QKeySequence("Ctrl+O"))
        act_open.triggered.connect(self._action_open_files)
        file_menu.addAction(act_open)

        act_add_files = QAction(self._icon_add_pl, "Add &Files to Playlist...", self)
        act_add_files.triggered.connect(self._action_add_files)
        file_menu.addAction(act_add_files)

        act_add_folder = QAction(self._icon_folder, "Add Fol&der to Playlist...", self)
        act_add_folder.setShortcut(QKeySequence("Ctrl+D"))
        act_add_folder.triggered.connect(self._action_add_folder)
        file_menu.addAction(act_add_folder)

        file_menu.addSeparator()
        act_new_pl = QAction(self._icon_add_pl, "&New Playlist", self)
        act_new_pl.setShortcut(QKeySequence("Ctrl+T"))
        act_new_pl.triggered.connect(self.create_playlist_tab)
        file_menu.addAction(act_new_pl)

        act_load_m3u = QAction(self._icon_folder, "&Load Playlist (M3U/M3U8)...", self)
        act_load_m3u.triggered.connect(self._action_load_m3u)
        file_menu.addAction(act_load_m3u)

        act_save_m3u = QAction(self._icon_music, "&Save Playlist (M3U/M3U8)...", self)
        act_save_m3u.triggered.connect(self._action_save_m3u)
        file_menu.addAction(act_save_m3u)

        file_menu.addSeparator()
        act_exit = QAction("E&xit", self)
        act_exit.setShortcut(QKeySequence("Ctrl+Q"))
        act_exit.triggered.connect(self.close)
        file_menu.addAction(act_exit)

        # Playback menu
        pb_menu = menu_bar.addMenu("&Playback")
        act_pp = QAction(self._icon_play, "Play / &Pause", self)
        act_pp.triggered.connect(self.toggle_play_pause)
        pb_menu.addAction(act_pp)

        act_stop = QAction(self._icon_stop, "&Stop", self)
        act_stop.triggered.connect(self.stop_playback)
        pb_menu.addAction(act_stop)

        act_prev = QAction(self._icon_prev, "P&revious", self)
        act_prev.triggered.connect(self.play_previous)
        pb_menu.addAction(act_prev)

        act_next = QAction(self._icon_next, "&Next", self)
        act_next.triggered.connect(self.play_next)
        pb_menu.addAction(act_next)

        pb_menu.addSeparator()
        order_menu = pb_menu.addMenu("&Order")
        self._order_action_group = QActionGroup(self)
        self._order_actions: dict[PlaybackOrder, QAction] = {}
        for order in PlaybackOrder:
            act = QAction(order.value, self, checkable=True)
            if order == PlaybackOrder.DEFAULT:
                act.setChecked(True)
            act.triggered.connect(lambda _chk, o=order: self.set_playback_order(o))
            self._order_action_group.addAction(act)
            order_menu.addAction(act)
            self._order_actions[order] = act

        # View menu
        view_menu = menu_bar.addMenu("&View")
        self._act_toggle_sidebar = QAction("Show &Album Art && Properties", self, checkable=True)
        self._act_toggle_sidebar.setChecked(True)
        self._act_toggle_sidebar.toggled.connect(self._sidebar.setVisible)
        view_menu.addAction(self._act_toggle_sidebar)

        self._act_dark_theme = QAction("&Dark Theme", self, checkable=True)
        self._act_dark_theme.toggled.connect(self._set_dark_theme)
        view_menu.addAction(self._act_dark_theme)

        # Help menu
        help_menu = menu_bar.addMenu("&Help")
        act_about = QAction("&Supported Formats && Shortcuts", self)
        act_about.triggered.connect(self._show_about_dialog)
        help_menu.addAction(act_about)

    def _build_shortcuts(self) -> None:
        QShortcut(QKeySequence(Qt.Key.Key_Space), self, self._shortcut_play_pause)
        QShortcut(QKeySequence(Qt.Key.Key_Return), self._table, self._shortcut_play_selected)
        QShortcut(QKeySequence(Qt.Key.Key_Enter), self._table, self._shortcut_play_selected)
        QShortcut(QKeySequence(Qt.Key.Key_Delete), self._table, self._shortcut_remove_selected)
        QShortcut(QKeySequence("Ctrl+F"), self, self._focus_filter)
        QShortcut(QKeySequence("Ctrl+Left"), self, self.play_previous)
        QShortcut(QKeySequence("Ctrl+Right"), self, self.play_next)
        QShortcut(QKeySequence(Qt.Key.Key_Left), self, lambda: self._seek_relative(-5.0))
        QShortcut(QKeySequence(Qt.Key.Key_Right), self, lambda: self._seek_relative(5.0))
        QShortcut(QKeySequence("Ctrl+Up"), self, lambda: self._adjust_volume(5))
        QShortcut(QKeySequence("Ctrl+Down"), self, lambda: self._adjust_volume(-5))

    # --- Theme & Persistence ---

    def _set_dark_theme(self, enabled: bool) -> None:
        self._dark_theme = bool(enabled)
        self._apply_theme()

    def _apply_theme(self) -> None:
        self.setStyleSheet(DARK_STYLESHEET if self._dark_theme else LIGHT_STYLESHEET)

    def _load_persisted_session(self) -> None:
        data = load_session(self._session_path)
        if not data:
            return
        playlists: list[PlaylistData] = data.get("playlists") or []
        if playlists:
            self._playlists = playlists
        self._active_tab_index = max(
            0, min(int(data.get("active_playlist_index", 0)), len(self._playlists) - 1)
        )
        self._playing_playlist_index = self._active_tab_index

        vol = float(data.get("volume", 0.8))
        muted = bool(data.get("muted", False))
        self._vol_slider.setValue(int(round(vol * 100)))
        self._engine.volume = vol
        self._engine.muted = muted
        self._btn_mute.setIcon(self._icon_vol_mute if muted else self._icon_vol_on)

        order = data.get("playback_order", PlaybackOrder.DEFAULT)
        self.set_playback_order(order)

        self._dark_theme = bool(data.get("dark_theme", False))
        self._act_dark_theme.setChecked(self._dark_theme)

        col_widths = data.get("column_widths") or []
        if col_widths:
            self._table.set_column_widths(col_widths)
        col_order = data.get("column_order") or []
        if col_order:
            self._table.set_column_order(col_order)

    def closeEvent(self, event: QCloseEvent) -> None:
        save_session(
            self._session_path,
            self._playlists,
            self._active_tab_index,
            self._engine.volume,
            self._engine.muted,
            self._playback_order,
            self._dark_theme,
            column_widths=self._table.get_column_widths(),
            column_order=self._table.get_column_order(),
        )
        self._engine.close()
        for worker in self._workers:
            if worker.isRunning():
                worker.wait(1000)
        super().closeEvent(event)

    # --- File & Playlist Actions ---

    def _audio_file_filter(self) -> str:
        exts = " ".join(f"*{ext}" for ext in sorted(SUPPORTED_EXTENSIONS))
        return f"Audio Files ({exts});;All Files (*.*)"

    def _action_open_files(self) -> None:
        files, _ = QFileDialog.getOpenFileNames(
            self, "Open Audio File(s)", "", self._audio_file_filter()
        )
        if files:
            self._enqueue_paths(self._active_tab_index, files, play_first=True)

    def _action_add_files(self) -> None:
        files, _ = QFileDialog.getOpenFileNames(
            self, "Add Files to Playlist", "", self._audio_file_filter()
        )
        if files:
            self._enqueue_paths(self._active_tab_index, files, play_first=False)

    def _action_add_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Add Folder to Playlist")
        if folder:
            self._enqueue_paths(self._active_tab_index, [folder], play_first=False)

    def _on_paths_dropped(self, paths: list[str]) -> None:
        self._enqueue_paths(self._active_tab_index, paths, play_first=False)

    def _enqueue_paths(self, playlist_index: int, paths: list[str], play_first: bool) -> None:
        self._status_left.setText("Scanning audio files...")
        worker = TrackImportWorker(playlist_index, paths, play_first=play_first)
        worker.finished_batch.connect(self._on_tracks_imported)
        worker.finished.connect(lambda w=worker: self._cleanup_worker(w))
        self._workers.append(worker)
        worker.start()

    def _cleanup_worker(self, worker: TrackImportWorker) -> None:
        if worker in self._workers:
            self._workers.remove(worker)
        worker.deleteLater()

    def _on_tracks_imported(
        self, playlist_index: int, tracks: list[TrackInfo], play_first: bool
    ) -> None:
        if playlist_index >= len(self._playlists):
            self._update_status_summary()
            return
        if not tracks:
            self._status_left.setText("No supported audio files found.")
            return

        pl = self._playlists[playlist_index]
        start_idx = len(pl.tracks)
        pl.tracks.extend(tracks)

        if playlist_index == self._active_tab_index:
            self._refresh_table()
        self._update_status_summary()
        self._status_left.setText(f"Added {len(tracks)} track(s) to '{pl.name}'.")

        if play_first:
            self._play_track(playlist_index, start_idx)

    def _action_load_m3u(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Load Playlist", "", "Playlist Files (*.m3u *.m3u8);;All Files (*.*)"
        )
        if not path:
            return
        tracks = import_m3u(path)
        if not tracks:
            QMessageBox.information(self, "Load Playlist", "No valid tracks found in playlist.")
            return
        name = Path(path).stem
        self._playlists.append(PlaylistData(name=name, tracks=tracks))
        self._active_tab_index = len(self._playlists) - 1
        self._refresh_tabs()
        self._refresh_table()
        self._update_status_summary()

    def _action_save_m3u(self) -> None:
        pl = self._active_playlist()
        path, _ = QFileDialog.getSaveFileName(
            self, "Save Playlist", f"{pl.name}.m3u8", "M3U8 Playlist (*.m3u8);;M3U Playlist (*.m3u)"
        )
        if path:
            export_m3u(pl, path)
            self._status_left.setText(f"Saved playlist to '{Path(path).name}'.")

    # --- Tabs & Table ---

    def _refresh_tabs(self) -> None:
        self._tab_bar.blockSignals(True)
        try:
            while self._tab_bar.count() > 0:
                self._tab_bar.removeTab(0)
            for pl in self._playlists:
                self._tab_bar.addTab(pl.name)
            self._tab_bar.setCurrentIndex(self._active_tab_index)
            self._tab_bar.setTabsClosable(len(self._playlists) > 1)
        finally:
            self._tab_bar.blockSignals(False)

    def create_playlist_tab(self) -> None:
        name, ok = QInputDialog.getText(
            self, "New Playlist", "Playlist name:", text=f"Playlist {len(self._playlists) + 1}"
        )
        if ok and name.strip():
            self._playlists.append(PlaylistData(name=name.strip()))
            self._active_tab_index = len(self._playlists) - 1
            self._refresh_tabs()
            self._refresh_table()
            self._update_status_summary()

    def _rename_playlist_tab(self, index: int) -> None:
        if not (0 <= index < len(self._playlists)):
            return
        name, ok = QInputDialog.getText(
            self, "Rename Playlist", "New name:", text=self._playlists[index].name
        )
        if ok and name.strip():
            self._playlists[index].name = name.strip()
            self._refresh_tabs()

    def _close_playlist_tab(self, index: int) -> None:
        if len(self._playlists) <= 1 or not (0 <= index < len(self._playlists)):
            return
        if index == self._playing_playlist_index:
            self.stop_playback()
        elif index < self._playing_playlist_index:
            self._playing_playlist_index -= 1
        del self._playlists[index]
        self._active_tab_index = max(0, min(self._active_tab_index, len(self._playlists) - 1))
        self._refresh_tabs()
        self._refresh_table()
        self._update_status_summary()

    def _on_tab_changed(self, index: int) -> None:
        if 0 <= index < len(self._playlists):
            self._active_tab_index = index
            self._refresh_table()
            self._update_status_summary()

    def _refresh_table(self) -> None:
        pl = self._active_playlist()
        playing_idx = (
            pl.current_index
            if (
                self._active_tab_index == self._playing_playlist_index
                and self._engine.state != PlaybackState.STOPPED
            )
            else -1
        )
        is_paused = self._engine.state == PlaybackState.PAUSED
        self._table.populate(pl.tracks, playing_idx, is_paused, self._filter_edit.text())

    def _on_filter_changed(self, text: str) -> None:
        self._table.apply_filter(self._active_playlist().tracks, text)

    def _remove_rows_in_active_tab(self, rows: list[int]) -> None:
        pl = self._active_playlist()
        row_set = set(rows)
        is_playing_tab = self._active_tab_index == self._playing_playlist_index

        if is_playing_tab and pl.current_index in row_set:
            self.stop_playback()
            pl.current_index = -1

        removed_before_current = sum(1 for r in row_set if r < pl.current_index)
        pl.tracks = [t for idx, t in enumerate(pl.tracks) if idx not in row_set]
        if pl.current_index >= 0:
            pl.current_index = max(-1, pl.current_index - removed_before_current)

        self._refresh_table()
        self._update_status_summary()

    def _move_row_in_active_tab(self, index: int, delta: int) -> None:
        pl = self._active_playlist()
        target = index + delta
        if not (0 <= index < len(pl.tracks) and 0 <= target < len(pl.tracks)):
            return
        pl.tracks[index], pl.tracks[target] = pl.tracks[target], pl.tracks[index]
        if pl.current_index == index:
            pl.current_index = target
        elif pl.current_index == target:
            pl.current_index = index
        self._refresh_table()
        self._table.selectRow(target)

    def _clear_active_playlist(self) -> None:
        pl = self._active_playlist()
        if self._active_tab_index == self._playing_playlist_index:
            self.stop_playback()
        pl.tracks.clear()
        pl.current_index = -1
        self._refresh_table()
        self._update_status_summary()

    def _open_track_folder(self, index: int) -> None:
        pl = self._active_playlist()
        if 0 <= index < len(pl.tracks):
            p = Path(pl.tracks[index].path)
            if p.exists() and os.name == "nt":
                subprocess.Popen(["explorer", "/select,", str(p)])

    # --- Playback Control ---

    def _play_row_in_active_tab(self, row: int) -> None:
        self._play_track(self._active_tab_index, row)

    def _play_track(self, playlist_index: int, track_index: int) -> None:
        if not (0 <= playlist_index < len(self._playlists)):
            return
        pl = self._playlists[playlist_index]
        if not (0 <= track_index < len(pl.tracks)):
            return

        self._playing_playlist_index = playlist_index
        pl.current_index = track_index
        track = pl.tracks[track_index]

        self._engine.play_file(track.path, start_pos=0.0, duration_hint=track.duration, track=track)
        self._update_now_playing_panel(track)
        self._refresh_playing_markers()
        if playlist_index == self._active_tab_index:
            item = self._table.item(track_index, 0)
            if item is not None:
                self._table.scrollToItem(item)
        self._update_transport_labels()

    def toggle_play_pause(self) -> None:
        state = self._engine.state
        if state == PlaybackState.STOPPED:
            pl = self._active_playlist()
            if not pl.tracks:
                return
            sel = self._table.first_selected_index()
            if sel is not None:
                idx = sel
            elif 0 <= pl.current_index < len(pl.tracks):
                idx = pl.current_index
            elif self._playback_order == PlaybackOrder.SHUFFLE:
                idx = random.randrange(len(pl.tracks))
            else:
                idx = 0
            self._play_track(self._active_tab_index, idx)
        else:
            self._engine.toggle_pause()
            self._refresh_playing_markers()
            self._update_transport_labels()

    def stop_playback(self) -> None:
        self._engine.stop()
        self._seek_slider.setValue(0)
        self._lbl_elapsed.setText("0:00")
        self._lbl_total.setText("0:00")
        self._now_title.setText("Stopped")
        self._now_artist.setText("")
        self._now_album.setText("")
        self._props_label.setText("No track loaded.")
        self._cover_label.setPixmap(self._default_cover)
        self._cover_label.setText("")
        self._refresh_playing_markers()
        self._update_transport_labels()

    def _pick_shuffle_index(self, pl: PlaylistData) -> int:
        if len(pl.tracks) <= 1:
            return 0
        choices = [i for i in range(len(pl.tracks)) if i != pl.current_index]
        return random.choice(choices)

    def play_next(self) -> None:
        pl = self._playing_playlist()
        if not pl.tracks:
            return
        if self._playback_order == PlaybackOrder.SHUFFLE:
            if 0 <= pl.current_index < len(pl.tracks):
                self._shuffle_history.append(pl.current_index)
                if len(self._shuffle_history) > 100:
                    self._shuffle_history = self._shuffle_history[-100:]
            nxt = self._pick_shuffle_index(pl)
        else:
            nxt = pl.current_index + 1 if pl.current_index >= 0 else 0
            if nxt >= len(pl.tracks):
                if self._playback_order in (
                    PlaybackOrder.REPEAT_PLAYLIST,
                    PlaybackOrder.REPEAT_TRACK,
                ):
                    nxt = 0
                else:
                    self.stop_playback()
                    return
        self._play_track(self._playing_playlist_index, nxt)

    def play_previous(self) -> None:
        pl = self._playing_playlist()
        if not pl.tracks:
            return
        if self._engine.position > 3.0 and self._engine.state != PlaybackState.STOPPED:
            self._engine.seek(0.0)
            return
        if self._playback_order == PlaybackOrder.SHUFFLE:
            prev: Optional[int] = None
            while self._shuffle_history:
                candidate = self._shuffle_history.pop()
                if 0 <= candidate < len(pl.tracks) and candidate != pl.current_index:
                    prev = candidate
                    break
            if prev is None:
                prev = self._pick_shuffle_index(pl)
        else:
            prev = pl.current_index - 1
            if prev < 0:
                prev = (
                    len(pl.tracks) - 1
                    if self._playback_order
                    in (PlaybackOrder.REPEAT_PLAYLIST, PlaybackOrder.REPEAT_TRACK)
                    else 0
                )
        self._play_track(self._playing_playlist_index, prev)

    def _on_track_finished(self) -> None:
        pl = self._playing_playlist()
        if not pl.tracks:
            self.stop_playback()
            return
        if self._playback_order == PlaybackOrder.REPEAT_TRACK:
            self._play_track(self._playing_playlist_index, max(0, pl.current_index))
        else:
            self.play_next()

    def _on_engine_error(self, message: str) -> None:
        self._status_left.setText(message)
        self._refresh_playing_markers()
        self._update_transport_labels()

    def set_playback_order(self, order: PlaybackOrder | str) -> None:
        try:
            resolved = order if isinstance(order, PlaybackOrder) else PlaybackOrder(str(order))
        except ValueError:
            return
        self._playback_order = resolved
        if resolved in self._order_actions:
            self._order_actions[resolved].setChecked(True)
        idx = self._order_combo.findText(resolved.value)
        if idx >= 0 and self._order_combo.currentIndex() != idx:
            self._order_combo.blockSignals(True)
            self._order_combo.setCurrentIndex(idx)
            self._order_combo.blockSignals(False)
        if hasattr(self, "_status_left") and self._engine.state == PlaybackState.STOPPED:
            self._status_left.setText(f"Order: {resolved.value}")

    def _on_order_combo_changed(self, index: int) -> None:
        if index < 0:
            return
        raw = self._order_combo.itemData(index) or self._order_combo.itemText(index)
        if raw:
            self.set_playback_order(str(raw))

    # --- Seek & Volume ---

    def _on_seek_pressed(self) -> None:
        self._seeking_with_slider = True

    def _on_seek_moved(self, value: int) -> None:
        dur = self._engine.duration
        if dur > 0:
            self._lbl_elapsed.setText(format_duration((value / 1000.0) * dur))

    def _on_seek_released(self) -> None:
        dur = self._engine.duration
        val = self._seek_slider.value()
        self._seeking_with_slider = False
        if dur > 0:
            if val >= 999 and self._engine.state == PlaybackState.PLAYING:
                self._on_track_finished()
                return
            target = (val / 1000.0) * dur
            self._engine.seek(target)

    def _seek_relative(self, delta: float) -> None:
        if self._filter_edit.hasFocus() or self._engine.state == PlaybackState.STOPPED:
            return
        self._engine.seek(self._engine.position + delta)

    def _on_volume_changed(self, value: int) -> None:
        self._engine.volume = value / 100.0
        self._lbl_vol.setText(f"{value}%")

    def _adjust_volume(self, delta: int) -> None:
        self._vol_slider.setValue(max(0, min(100, self._vol_slider.value() + delta)))

    def toggle_mute(self) -> None:
        self._engine.muted = not self._engine.muted
        self._btn_mute.setIcon(self._icon_vol_mute if self._engine.muted else self._icon_vol_on)

    # --- UI Updates ---

    def _on_timer_tick(self) -> None:
        state = self._engine.state
        if state == PlaybackState.STOPPED:
            return
        pos = self._engine.position
        dur = self._engine.duration
        if not self._seeking_with_slider:
            self._lbl_elapsed.setText(format_duration(pos))
            self._lbl_total.setText(format_duration(dur))
            if dur > 0:
                self._seek_slider.setValue(int(min(1000, max(0, (pos / dur) * 1000))))

    def _refresh_playing_markers(self) -> None:
        if self._active_tab_index == self._playing_playlist_index:
            pl = self._active_playlist()
            playing_idx = -1 if self._engine.state == PlaybackState.STOPPED else pl.current_index
            self._table.update_playing_marker(
                playing_idx, self._engine.state == PlaybackState.PAUSED
            )
        else:
            self._table.update_playing_marker(-1, False)

    def _update_transport_labels(self) -> None:
        state = self._engine.state
        if state == PlaybackState.PLAYING:
            self._btn_play_pause.setIcon(self._icon_pause)
            track = self._playing_playlist().current_track()
            if track:
                self.setWindowTitle(f"{track.artist + ' - ' if track.artist else ''}{track.display_title} — FoobarLite")
                self._status_left.setText(f"Playing: {track.tech_summary}")
        elif state == PlaybackState.PAUSED:
            self._btn_play_pause.setIcon(self._icon_play)
            track = self._playing_playlist().current_track()
            if track:
                self._status_left.setText(f"Paused: {track.display_title}")
        else:
            self._btn_play_pause.setIcon(self._icon_play)
            self.setWindowTitle("FoobarLite")
            self._status_left.setText("Stopped")

    @staticmethod
    def _rounded_pixmap(src: QPixmap, size: int, radius: int = 12) -> QPixmap:
        scaled = src.scaled(
            size,
            size,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        out = QPixmap(scaled.size())
        out.fill(Qt.GlobalColor.transparent)
        p = QPainter(out)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        clip = QPainterPath()
        clip.addRoundedRect(0, 0, scaled.width(), scaled.height(), radius, radius)
        p.setClipPath(clip)
        p.drawPixmap(0, 0, scaled)
        p.end()
        return out

    def _update_now_playing_panel(self, track: TrackInfo) -> None:
        self._now_title.setText(track.display_title)
        self._now_artist.setText(track.artist or "Unknown Artist")
        self._now_album.setText(track.album)
        self._lbl_total.setText(format_duration(track.duration))

        channels_str = "Stereo" if track.channels == 2 else ("Mono" if track.channels == 1 else f"{track.channels}ch")
        file_display = (
            f"{Path(track.path).name} -> {track.internal_path}"
            if track.internal_path
            else Path(track.path).name
        )
        props = [
            f"Codec: {track.codec or 'Unknown'}",
            f"Bitrate: {track.bitrate} kbps" if track.bitrate else "Bitrate: -",
            f"Sample Rate: {track.sample_rate} Hz" if track.sample_rate else "Sample Rate: -",
            f"Bit Depth: {track.bit_depth}-bit" if track.bit_depth else "Bit Depth: -",
            f"Channels: {channels_str}" if track.channels else "Channels: -",
            f"File: {file_display}",
        ]
        self._props_label.setText("\n".join(props))

        cover_bytes = extract_cover_art_for_track(track)
        if cover_bytes:
            pixmap = QPixmap()
            if pixmap.loadFromData(cover_bytes):
                self._cover_label.setPixmap(self._rounded_pixmap(pixmap, 200))
                self._cover_label.setText("")
                return
        self._cover_label.setPixmap(self._default_cover)
        self._cover_label.setText("")

    def _update_status_summary(self) -> None:
        pl = self._active_playlist()
        count = len(pl.tracks)
        dur = format_duration(pl.total_duration)
        self._status_right.setText(f"{count} track{'s' if count != 1 else ''} | {dur}")

    # --- Shortcuts Helpers ---

    def _shortcut_play_pause(self) -> None:
        if not self._filter_edit.hasFocus():
            self.toggle_play_pause()

    def _shortcut_play_selected(self) -> None:
        idx = self._table.first_selected_index()
        if idx is not None:
            self._play_track(self._active_tab_index, idx)

    def _shortcut_remove_selected(self) -> None:
        rows = self._table.selected_track_indices()
        if rows:
            self._remove_rows_in_active_tab(rows)

    def _focus_filter(self) -> None:
        self._filter_edit.setFocus()
        self._filter_edit.selectAll()

    def _show_about_dialog(self) -> None:
        exts = ", ".join(sorted(e.lstrip(".").upper() for e in SUPPORTED_EXTENSIONS))
        QMessageBox.information(
            self,
            "FoobarLite — Formats & Shortcuts",
            f"<b>Supported Formats:</b><br>{exts}<br><br>"
            "<b>Shortcuts:</b><br>"
            "• <b>Space</b>: Play / Pause<br>"
            "• <b>Enter</b>: Play selected track<br>"
            "• <b>Delete</b>: Remove selected track(s)<br>"
            "• <b>Left / Right</b>: Seek -5s / +5s<br>"
            "• <b>Ctrl+Left / Ctrl+Right</b>: Previous / Next track<br>"
            "• <b>Ctrl+Up / Ctrl+Down</b>: Volume +5% / -5%<br>"
            "• <b>Ctrl+O / Ctrl+D</b>: Open files / Add folder<br>"
            "• <b>Ctrl+F</b>: Filter playlist<br>"
            "• <b>Ctrl+T</b>: New playlist tab",
        )
