"""Playlist scanning, M3U/M3U8 import/export, and session persistence."""

from __future__ import annotations

import json
import os
from dataclasses import asdict
from pathlib import Path
from typing import Iterable

from src.metadata import read_track_info
from src.models import (
    SUPPORTED_EXTENSIONS,
    PlaybackOrder,
    PlaylistData,
    TrackInfo,
)
from src.nrg_reader import read_nrg_tracks


def read_tracks_for_path(path: str | Path) -> list[TrackInfo]:
    """Expand a supported file path into one or more TrackInfo entries (handles .nrg disc images)."""
    p = Path(path)
    if p.suffix.lower() == ".nrg":
        return read_nrg_tracks(p)
    return [read_track_info(p)]


def is_supported_audio(path: str | Path) -> bool:
    """Return True if the file extension is a supported audio format."""
    return Path(path).suffix.lower() in SUPPORTED_EXTENSIONS


def scan_paths(paths: Iterable[str | Path]) -> list[Path]:
    """Expand files and directories recursively into a sorted list of supported audio files."""
    found: list[Path] = []
    seen: set[Path] = set()

    for item in paths:
        p = Path(item)
        if p.is_file():
            resolved = p.resolve()
            if is_supported_audio(resolved) and resolved not in seen:
                seen.add(resolved)
                found.append(resolved)
        elif p.is_dir():
            for root, _dirs, files in os.walk(p):
                root_path = Path(root)
                for fname in sorted(files):
                    fpath = (root_path / fname).resolve()
                    if is_supported_audio(fpath) and fpath not in seen:
                        seen.add(fpath)
                        found.append(fpath)
    return found


def export_m3u(playlist: PlaylistData, destination: str | Path) -> None:
    """Write a playlist to an M3U/M3U8 file."""
    dest = Path(destination)
    lines = ["#EXTM3U"]
    for track in playlist.tracks:
        dur = int(round(track.duration)) if track.duration > 0 else -1
        label = f"{track.artist} - {track.display_title}" if track.artist else track.display_title
        lines.append(f"#EXTINF:{dur},{label}")
        lines.append(track.path)
    dest.write_text("\n".join(lines) + "\n", encoding="utf-8")


def import_m3u(source: str | Path) -> list[TrackInfo]:
    """Load tracks from an M3U/M3U8 playlist file."""
    src = Path(source)
    base_dir = src.parent
    tracks: list[TrackInfo] = []
    for raw_line in src.read_text(encoding="utf-8-sig", errors="replace").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        p = Path(line)
        if not p.is_absolute():
            p = (base_dir / p).resolve()
        if p.is_file() and is_supported_audio(p):
            tracks.extend(read_tracks_for_path(p))
    return tracks


def save_session(
    session_file: str | Path,
    playlists: list[PlaylistData],
    active_playlist_index: int,
    volume: float,
    muted: bool,
    playback_order: PlaybackOrder,
    dark_theme: bool,
    column_widths: list[int] | None = None,
    column_order: list[int] | None = None,
) -> None:
    """Persist playlists and player settings to JSON."""
    payload = {
        "active_playlist_index": active_playlist_index,
        "volume": volume,
        "muted": muted,
        "playback_order": playback_order.value,
        "dark_theme": dark_theme,
        "column_widths": column_widths or [],
        "column_order": column_order or [],
        "playlists": [
            {
                "name": pl.name,
                "current_index": pl.current_index,
                "tracks": [asdict(t) for t in pl.tracks],
            }
            for pl in playlists
        ],
    }
    target = Path(session_file)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def load_session(session_file: str | Path) -> dict:
    """Load persisted playlists and player settings from JSON."""
    src = Path(session_file)
    if not src.is_file():
        return {}
    try:
        data = json.loads(src.read_text(encoding="utf-8"))
        playlists: list[PlaylistData] = []
        for pl_raw in data.get("playlists", []):
            tracks = [TrackInfo(**t) for t in pl_raw.get("tracks", [])]
            playlists.append(
                PlaylistData(
                    name=pl_raw.get("name", "Default"),
                    tracks=tracks,
                    current_index=int(pl_raw.get("current_index", -1)),
                )
            )
        return {
            "playlists": playlists,
            "active_playlist_index": int(data.get("active_playlist_index", 0)),
            "volume": float(data.get("volume", 0.8)),
            "muted": bool(data.get("muted", False)),
            "playback_order": PlaybackOrder(
                data.get("playback_order", PlaybackOrder.DEFAULT.value)
            ),
            "dark_theme": bool(data.get("dark_theme", False)),
            "column_widths": [
                int(w) for w in (data.get("column_widths") or []) if isinstance(w, (int, float))
            ],
            "column_order": [
                int(c) for c in (data.get("column_order") or []) if isinstance(c, (int, float))
            ],
        }
    except Exception:
        return {}
