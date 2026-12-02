"""UI tests for MainWindow playlist, filter, playback order, 3D icons, and movable/resizable columns."""

from __future__ import annotations

import os
from pathlib import Path
from unittest.mock import MagicMock

from PySide6.QtWidgets import QApplication, QHeaderView

from src.models import PlaybackOrder, TrackInfo
from src.ui.icons import create_app_icon, save_windows_ico
from src.ui.main_window import MainWindow


def _get_app() -> QApplication:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def test_main_window_playlist_and_filter(tmp_path: Path, monkeypatch) -> None:
    _get_app()
    monkeypatch.setattr(MainWindow, "_session_path", property(lambda _self: tmp_path / "session.json"))
    win = MainWindow()

    assert not win.windowIcon().isNull()
    assert not win._btn_play_pause.icon().isNull()  # noqa: SLF001

    tracks = [
        TrackInfo(path=str(tmp_path / "a.flac"), title="Blue Sky", artist="Artist One", codec="FLAC"),
        TrackInfo(path=str(tmp_path / "b.ape"), title="Red Moon", artist="Artist Two", codec="APE"),
    ]
    win._on_tracks_imported(0, tracks, play_first=False)  # noqa: SLF001
    assert win._table.rowCount() == 2  # noqa: SLF001

    win._filter_edit.setText("Blue")  # noqa: SLF001
    assert not win._table.isRowHidden(0)  # noqa: SLF001
    assert win._table.isRowHidden(1)  # noqa: SLF001

    win._act_dark_theme.setChecked(True)  # noqa: SLF001
    assert win._dark_theme is True  # noqa: SLF001
    win.close()


def test_playback_order_combobox_and_transitions(tmp_path: Path, monkeypatch) -> None:
    _get_app()
    monkeypatch.setattr(MainWindow, "_session_path", property(lambda _self: tmp_path / "session.json"))
    win = MainWindow()
    win._engine.play_file = MagicMock()  # type: ignore[method-assign]  # noqa: SLF001
    win._engine.stop = MagicMock()  # type: ignore[method-assign]  # noqa: SLF001

    tracks = [
        TrackInfo(path=str(tmp_path / "1.mp3"), title="One"),
        TrackInfo(path=str(tmp_path / "2.mp3"), title="Two"),
        TrackInfo(path=str(tmp_path / "3.mp3"), title="Three"),
    ]
    win._on_tracks_imported(0, tracks, play_first=False)  # noqa: SLF001

    for idx, expected_order in enumerate(PlaybackOrder):
        win._order_combo.setCurrentIndex(idx)  # noqa: SLF001
        assert win._playback_order == expected_order  # noqa: SLF001
        assert win._order_actions[expected_order].isChecked()  # noqa: SLF001

    # 1. Repeat (Track)
    win._order_combo.setCurrentText(PlaybackOrder.REPEAT_TRACK.value)  # noqa: SLF001
    win._play_track(0, 1)  # noqa: SLF001
    win._on_track_finished()  # noqa: SLF001
    assert win._playlists[0].current_index == 1  # noqa: SLF001

    # 2. Repeat (Playlist)
    win._order_combo.setCurrentText(PlaybackOrder.REPEAT_PLAYLIST.value)  # noqa: SLF001
    win._play_track(0, 2)  # noqa: SLF001
    win._on_track_finished()  # noqa: SLF001
    assert win._playlists[0].current_index == 0  # noqa: SLF001

    # 3. Default
    win._order_combo.setCurrentText(PlaybackOrder.DEFAULT.value)  # noqa: SLF001
    win._play_track(0, 2)  # noqa: SLF001
    win._on_track_finished()  # noqa: SLF001
    win._engine.stop.assert_called()  # noqa: SLF001

    # 4. Shuffle
    win._order_combo.setCurrentText(PlaybackOrder.SHUFFLE.value)  # noqa: SLF001
    win._play_track(0, 0)  # noqa: SLF001
    win.play_next()
    shuffled_idx = win._playlists[0].current_index  # noqa: SLF001
    assert shuffled_idx in (1, 2)
    win.play_previous()
    assert win._playlists[0].current_index == 0  # noqa: SLF001

    win.close()


def test_playlist_columns_movable_resizable_and_persisted(tmp_path: Path, monkeypatch) -> None:
    _get_app()
    session_path = tmp_path / "session.json"
    monkeypatch.setattr(MainWindow, "_session_path", property(lambda _self: session_path))
    win = MainWindow()

    header = win._table.horizontalHeader()  # noqa: SLF001
    assert header.sectionsMovable() is True
    for col in range(win._table.columnCount()):  # noqa: SLF001
        assert header.sectionResizeMode(col) == QHeaderView.ResizeMode.Interactive

    # Reorder columns: put Title (3) before Artist (2), and Duration (7) before Codec (5)
    custom_order = [0, 1, 3, 2, 4, 7, 5, 6]
    win._table.set_column_order(custom_order)  # noqa: SLF001
    assert win._table.get_column_order() == custom_order  # noqa: SLF001

    win._table.setColumnWidth(3, 380)  # noqa: SLF001
    win._table.setColumnWidth(7, 110)  # noqa: SLF001
    win.close()

    # Verify both column order and widths persist across restart
    win2 = MainWindow()
    assert win2._table.get_column_order() == custom_order  # noqa: SLF001
    assert win2._table.columnWidth(3) == 380  # noqa: SLF001
    assert win2._table.columnWidth(7) == 110  # noqa: SLF001

    win2._table.reset_columns()  # noqa: SLF001
    assert win2._table.get_column_order() == list(range(8))  # noqa: SLF001
    win2.close()


def test_windows_ico_generation(tmp_path: Path) -> None:
    _get_app()
    ico_file = save_windows_ico(tmp_path / "test_icon.ico")
    assert ico_file.is_file()
    raw = ico_file.read_bytes()
    # Standard ICO header: reserved=0, type=1, count=7
    assert raw[:6] == b"\x00\x00\x01\x00\x07\x00"
    assert not create_app_icon().isNull()
