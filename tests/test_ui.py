"""UI smoke tests for MainWindow playlist and filter interactions."""

from __future__ import annotations

import os
from pathlib import Path

from PySide6.QtWidgets import QApplication

from src.models import TrackInfo
from src.ui.main_window import MainWindow


def _get_app() -> QApplication:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def test_main_window_playlist_and_filter(tmp_path: Path, monkeypatch) -> None:
    _get_app()
    win = MainWindow()
    monkeypatch.setattr(MainWindow, "_session_path", property(lambda _self: tmp_path / "session.json"))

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
