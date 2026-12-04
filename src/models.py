"""Core data models and constants for FoobarLite."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Optional

SUPPORTED_EXTENSIONS: frozenset[str] = frozenset(
    {
        ".mp3",
        ".flac",
        ".ape",
        ".wav",
        ".aac",
        ".m4a",
        ".ogg",
        ".opus",
        ".wma",
        ".alac",
        ".wv",
        ".aiff",
        ".aif",
        ".nrg",
    }
)


class PlaybackOrder(str, Enum):
    """Supported playlist traversal modes."""

    DEFAULT = "Default"
    REPEAT_PLAYLIST = "Repeat (Playlist)"
    REPEAT_TRACK = "Repeat (Track)"
    SHUFFLE = "Shuffle"


@dataclass
class TrackInfo:
    """Metadata and audio stream details for a single audio track."""

    path: str
    title: str = ""
    artist: str = ""
    album: str = ""
    track_number: str = ""
    duration: float = 0.0
    codec: str = ""
    bitrate: int = 0  # kbps
    sample_rate: int = 0  # Hz
    channels: int = 0
    bit_depth: int = 0
    subsong_type: str = ""  # "", "nrg_audio", or "nrg_data"
    internal_path: str = ""  # Path inside disc image for nrg_data
    byte_offset: int = 0
    byte_length: int = 0
    file_lba: int = 0
    sector_size: int = 2048
    sector_data_offset: int = 0

    def __post_init__(self) -> None:
        if not self.title:
            self.title = Path(self.internal_path or self.path).stem

    @property
    def display_title(self) -> str:
        return self.title or Path(self.path).stem

    @property
    def duration_str(self) -> str:
        return format_duration(self.duration)

    @property
    def tech_summary(self) -> str:
        parts: list[str] = []
        if self.codec:
            parts.append(self.codec.upper())
        if self.bitrate > 0:
            parts.append(f"{self.bitrate} kbps")
        if self.sample_rate > 0:
            parts.append(f"{self.sample_rate} Hz")
        if self.bit_depth > 0:
            parts.append(f"{self.bit_depth}-bit")
        if self.channels == 1:
            parts.append("Mono")
        elif self.channels == 2:
            parts.append("Stereo")
        elif self.channels > 2:
            parts.append(f"{self.channels}ch")
        return " | ".join(parts) if parts else "Unknown"

    def matches_filter(self, query: str) -> bool:
        if not query:
            return True
        q = query.strip().lower()
        if not q:
            return True
        return (
            q in self.title.lower()
            or q in self.artist.lower()
            or q in self.album.lower()
            or q in Path(self.path).name.lower()
            or q in self.codec.lower()
        )


@dataclass
class PlaylistData:
    """In-memory representation of a single playlist tab."""

    name: str
    tracks: list[TrackInfo] = field(default_factory=list)
    current_index: int = -1

    @property
    def total_duration(self) -> float:
        return sum(max(0.0, t.duration) for t in self.tracks)

    def current_track(self) -> Optional[TrackInfo]:
        if 0 <= self.current_index < len(self.tracks):
            return self.tracks[self.current_index]
        return None


def format_duration(seconds: float) -> str:
    """Format seconds into M:SS or H:MM:SS."""
    if seconds <= 0:
        return "0:00"
    total = int(round(seconds))
    hours, rem = divmod(total, 3600)
    minutes, secs = divmod(rem, 60)
    if hours > 0:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes}:{secs:02d}"
