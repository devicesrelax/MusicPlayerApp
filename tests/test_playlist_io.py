"""Tests for playlist scanning, M3U import/export, and JSON session persistence."""

from __future__ import annotations

from pathlib import Path

from src.models import PlaybackOrder, PlaylistData, TrackInfo
from src.playlist_io import (
    export_m3u,
    import_m3u,
    is_supported_audio,
    load_session,
    save_session,
    scan_paths,
)


def test_supported_extensions() -> None:
    for ext in (".mp3", ".flac", ".ape", ".wav", ".aac", ".m4a", ".ogg", ".opus", ".wma"):
        assert is_supported_audio(f"song{ext}")
        assert is_supported_audio(f"SONG{ext.upper()}")
    assert not is_supported_audio("readme.txt")
    assert not is_supported_audio("cover.jpg")


def test_scan_paths_recursive(tmp_path: Path) -> None:
    sub = tmp_path / "album"
    sub.mkdir()
    f1 = tmp_path / "a.mp3"
    f2 = sub / "b.ape"
    f3 = sub / "c.flac"
    ignored = sub / "notes.txt"
    for f in (f1, f2, f3, ignored):
        f.write_bytes(b"")

    found = scan_paths([f1, sub])
    assert found == [f1.resolve(), f2.resolve(), f3.resolve()]


def test_m3u_export_and_import(tmp_path: Path) -> None:
    track1 = tmp_path / "one.wav"
    track2 = tmp_path / "two.ape"
    track1.write_bytes(b"")
    track2.write_bytes(b"")

    pl = PlaylistData(
        name="MyList",
        tracks=[
            TrackInfo(path=str(track1.resolve()), title="One", artist="Artist A", duration=12.0),
            TrackInfo(path=str(track2.resolve()), title="Two", artist="Artist B", duration=34.0),
        ],
    )
    m3u_path = tmp_path / "list.m3u8"
    export_m3u(pl, m3u_path)
    loaded = import_m3u(m3u_path)

    assert len(loaded) == 2
    assert loaded[0].path == str(track1.resolve())
    assert loaded[1].path == str(track2.resolve())


def test_session_save_and_load(tmp_path: Path) -> None:
    session_file = tmp_path / "session.json"
    pl = PlaylistData(
        name="Favorites",
        tracks=[TrackInfo(path="C:/music/song.flac", title="Song", artist="Band", duration=180.0)],
        current_index=0,
    )
    save_session(
        session_file,
        playlists=[pl],
        active_playlist_index=0,
        volume=0.65,
        muted=True,
        playback_order=PlaybackOrder.SHUFFLE,
        dark_theme=True,
    )

    loaded = load_session(session_file)
    assert loaded["active_playlist_index"] == 0
    assert loaded["volume"] == 0.65
    assert loaded["muted"] is True
    assert loaded["playback_order"] == PlaybackOrder.SHUFFLE
    assert loaded["dark_theme"] is True
    assert len(loaded["playlists"]) == 1
    assert loaded["playlists"][0].name == "Favorites"
    assert loaded["playlists"][0].tracks[0].title == "Song"
