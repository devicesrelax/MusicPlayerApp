"""Playlist table widget with Explorer drag-and-drop, 3D status icons, and movable/resizable columns."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QAction, QDragEnterEvent, QDragMoveEvent, QDropEvent, QFont, QIcon
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHeaderView,
    QMenu,
    QTableWidget,
    QTableWidgetItem,
)

from src.models import TrackInfo
from src.ui.icons import icon_folder, icon_pause, icon_play, icon_stop

COLUMNS = ("", "#", "Artist", "Title", "Album", "Codec", "Bitrate", "Duration")
DEFAULT_COLUMN_WIDTHS = (32, 40, 145, 215, 145, 62, 72, 62)


class PlaylistTableWidget(QTableWidget):
    """Multi-column playlist view supporting file/folder drop, column reordering, and resizing."""

    paths_dropped = Signal(list)
    play_requested = Signal(int)
    remove_requested = Signal(list)
    move_requested = Signal(int, int)  # (index, delta)
    clear_requested = Signal()
    open_folder_requested = Signal(int)

    def __init__(self, parent=None) -> None:
        super().__init__(0, len(COLUMNS), parent)
        self.setHorizontalHeaderLabels(COLUMNS)
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setAlternatingRowColors(True)
        self.setShowGrid(False)
        self.setWordWrap(False)
        self.setIconSize(QSize(16, 16))
        self.verticalHeader().setVisible(False)
        self.verticalHeader().setDefaultSectionSize(24)
        self.setAcceptDrops(True)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)

        self._icon_play = icon_play()
        self._icon_pause = icon_pause()
        self._icon_stop = icon_stop()
        self._icon_folder = icon_folder()
        self._icon_empty = QIcon()

        header = self.horizontalHeader()
        header.setStretchLastSection(False)
        header.setMinimumSectionSize(24)
        header.setSectionsMovable(True)
        header.setHighlightSections(False)
        header.setToolTip("Drag column headers to reorder • Drag column borders to resize")
        header.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        header.customContextMenuRequested.connect(self._on_header_context_menu)

        for col, width in enumerate(DEFAULT_COLUMN_WIDTHS):
            header.setSectionResizeMode(col, QHeaderView.ResizeMode.Interactive)
            self.setColumnWidth(col, width)

        self.cellDoubleClicked.connect(self._on_double_click)
        self.customContextMenuRequested.connect(self._on_context_menu)

    def get_column_widths(self) -> list[int]:
        """Return current pixel widths of all logical columns."""
        return [self.columnWidth(col) for col in range(self.columnCount())]

    def set_column_widths(self, widths: list[int]) -> None:
        """Apply persisted column widths safely."""
        if not widths:
            return
        for col, width in enumerate(widths[: self.columnCount()]):
            if isinstance(width, int) and width >= 24:
                self.setColumnWidth(col, width)

    def get_column_order(self) -> list[int]:
        """Return logical column indices in their current left-to-right visual order."""
        header = self.horizontalHeader()
        return [header.logicalIndex(vis) for vis in range(self.columnCount())]

    def set_column_order(self, logical_order: list[int]) -> None:
        """Restore left-to-right visual column order from logical indices."""
        col_count = self.columnCount()
        if len(logical_order) != col_count or sorted(logical_order) != list(range(col_count)):
            return
        header = self.horizontalHeader()
        for target_vis, logical_col in enumerate(logical_order):
            current_vis = header.visualIndex(logical_col)
            if current_vis != target_vis:
                header.moveSection(current_vis, target_vis)

    def reset_columns(self) -> None:
        """Reset column order and widths back to defaults."""
        self.set_column_order(list(range(self.columnCount())))
        self.set_column_widths(list(DEFAULT_COLUMN_WIDTHS))

    def _on_header_context_menu(self, pos) -> None:
        header = self.horizontalHeader()
        menu = QMenu(self)
        act_reset = QAction("Reset Column Order && Widths", self)
        act_reset.triggered.connect(self.reset_columns)
        menu.addAction(act_reset)
        menu.exec(header.mapToGlobal(pos))

    def populate(
        self,
        tracks: list[TrackInfo],
        playing_index: int,
        is_paused: bool,
        filter_text: str = "",
    ) -> None:
        """Render tracks into the table and apply optional search filter."""
        self.setUpdatesEnabled(False)
        try:
            self.setRowCount(len(tracks))
            bold_font = QFont(self.font())
            bold_font.setBold(True)

            for row, track in enumerate(tracks):
                is_current = row == playing_index
                row_icon = (
                    self._icon_pause
                    if (is_current and is_paused)
                    else (self._icon_play if is_current else self._icon_empty)
                )
                track_no = track.track_number or str(row + 1)
                bitrate_txt = f"{track.bitrate} kbps" if track.bitrate > 0 else "-"

                values = (
                    "",
                    track_no,
                    track.artist or "Unknown Artist",
                    track.display_title,
                    track.album,
                    track.codec.upper() if track.codec else "",
                    bitrate_txt,
                    track.duration_str,
                )

                for col, text in enumerate(values):
                    item = QTableWidgetItem(text)
                    if col == 0:
                        item.setData(Qt.ItemDataRole.UserRole, row)
                        item.setIcon(row_icon)
                        item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                    elif col in (1, 6, 7):
                        item.setTextAlignment(
                            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
                        )
                    elif col == 5:
                        item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                    else:
                        item.setTextAlignment(
                            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
                        )
                    if is_current:
                        item.setFont(bold_font)
                    self.setItem(row, col, item)

                self.setRowHidden(row, not track.matches_filter(filter_text))
        finally:
            self.setUpdatesEnabled(True)

    def update_playing_marker(self, playing_index: int, is_paused: bool) -> None:
        """Update only the 3D playing icon & bold styling without rebuilding all rows."""
        normal_font = QFont(self.font())
        normal_font.setBold(False)
        bold_font = QFont(self.font())
        bold_font.setBold(True)

        for row in range(self.rowCount()):
            is_current = row == playing_index
            row_icon = (
                self._icon_pause
                if (is_current and is_paused)
                else (self._icon_play if is_current else self._icon_empty)
            )
            item0 = self.item(row, 0)
            if item0 is not None:
                item0.setIcon(row_icon)
                item0.setText("")
            target_font = bold_font if is_current else normal_font
            for col in range(self.columnCount()):
                cell = self.item(row, col)
                if cell is not None:
                    cell.setFont(target_font)

    def apply_filter(self, tracks: list[TrackInfo], filter_text: str) -> None:
        for row, track in enumerate(tracks):
            if row < self.rowCount():
                self.setRowHidden(row, not track.matches_filter(filter_text))

    def selected_track_indices(self) -> list[int]:
        rows = sorted({idx.row() for idx in self.selectionModel().selectedRows()})
        return rows

    def first_selected_index(self) -> Optional[int]:
        rows = self.selected_track_indices()
        return rows[0] if rows else None

    def _on_double_click(self, row: int, _col: int) -> None:
        self.play_requested.emit(row)

    def _on_context_menu(self, pos) -> None:
        selected = self.selected_track_indices()
        menu = QMenu(self)

        if selected:
            act_play = QAction(self._icon_play, "Play", self)
            act_play.triggered.connect(lambda: self.play_requested.emit(selected[0]))
            menu.addAction(act_play)

            if len(selected) == 1:
                idx = selected[0]
                act_up = QAction("Move Up", self)
                act_up.setEnabled(idx > 0)
                act_up.triggered.connect(lambda: self.move_requested.emit(idx, -1))
                menu.addAction(act_up)

                act_down = QAction("Move Down", self)
                act_down.setEnabled(idx < self.rowCount() - 1)
                act_down.triggered.connect(lambda: self.move_requested.emit(idx, 1))
                menu.addAction(act_down)

                act_folder = QAction(self._icon_folder, "Open Containing Folder", self)
                act_folder.triggered.connect(lambda: self.open_folder_requested.emit(idx))
                menu.addAction(act_folder)

            menu.addSeparator()
            act_remove = QAction(self._icon_stop, f"Remove ({len(selected)})", self)
            act_remove.triggered.connect(lambda: self.remove_requested.emit(selected))
            menu.addAction(act_remove)

        if self.rowCount() > 0:
            act_clear = QAction("Clear Playlist", self)
            act_clear.triggered.connect(self.clear_requested.emit)
            menu.addAction(act_clear)

        if menu.actions():
            menu.exec(self.viewport().mapToGlobal(pos))

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
        else:
            super().dragEnterEvent(event)

    def dragMoveEvent(self, event: QDragMoveEvent) -> None:
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
        else:
            super().dragMoveEvent(event)

    def dropEvent(self, event: QDropEvent) -> None:
        if event.mimeData().hasUrls():
            paths: list[str] = []
            for url in event.mimeData().urls():
                if url.isLocalFile():
                    local = url.toLocalFile()
                    if Path(local).exists():
                        paths.append(local)
            if paths:
                self.paths_dropped.emit(paths)
            event.acceptProposedAction()
        else:
            super().dropEvent(event)
