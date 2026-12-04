"""Metadata and album art extraction for FoobarLite."""

from __future__ import annotations

import base64
from pathlib import Path
from typing import Any, Optional

import av
import mutagen
from mutagen.flac import Picture

from src.models import TrackInfo

COVER_FILENAMES = (
    "cover.jpg",
    "cover.jpeg",
    "cover.png",
    "folder.jpg",
    "folder.jpeg",
    "folder.png",
    "front.jpg",
    "front.png",
)


def _first_tag(tags: object, keys: tuple[str, ...]) -> str:
    if not tags:
        return ""
    for key in keys:
        try:
            val = tags.get(key)  # type: ignore[union-attr]
        except Exception:
            val = None
        if val:
            if isinstance(val, (list, tuple)):
                item = str(val[0]).strip()
            else:
                item = str(val).strip()
            if item:
                return item
    return ""


def _extract_bit_depth(stream: av.audio.stream.AudioStream) -> int:
    ctx = stream.codec_context
    for attr in ("bits_per_raw_sample", "bits_per_coded_sample"):
        val = getattr(ctx, attr, 0) or 0
        if 8 <= val <= 64:
            return int(val)
    fmt = getattr(ctx, "format", None)
    if fmt is not None:
        name = getattr(fmt, "name", "")
        if "s16" in name or "u16" in name:
            return 16
        if "s24" in name:
            return 24
        if "s32" in name:
            return 32
        if "u8" in name:
            return 8
    return 0


def _read_track_info_impl(
    source: Any,
    path_str: str,
    display_name: str,
    file_size: int = 0,
) -> TrackInfo:
    """Shared tag + stream inspection for file paths and seekable streams."""
    p = Path(display_name)
    title = ""
    artist = ""
    album = ""
    track_number = ""
    duration = 0.0
    codec = p.suffix.lstrip(".").upper()
    bitrate = 0
    sample_rate = 0
    channels = 0
    bit_depth = 0

    # 1. Read tags via mutagen
    try:
        if hasattr(source, "seek"):
            source.seek(0)
        easy = mutagen.File(source, easy=True)
        if easy is not None:
            title = _first_tag(easy, ("title",))
            artist = _first_tag(easy, ("artist", "albumartist", "performer"))
            album = _first_tag(easy, ("album",))
            track_number = _first_tag(easy, ("tracknumber", "track"))
            if getattr(easy, "info", None) is not None:
                duration = float(getattr(easy.info, "length", 0.0) or 0.0)
                br = int(getattr(easy.info, "bitrate", 0) or 0)
                if br > 0:
                    bitrate = br // 1000
                sample_rate = int(getattr(easy.info, "sample_rate", 0) or 0)
                channels = int(getattr(easy.info, "channels", 0) or 0)
                bps = int(getattr(easy.info, "bits_per_sample", 0) or 0)
                if bps > 0:
                    bit_depth = bps
    except Exception:
        pass

    # 2. Inspect stream via PyAV/FFmpeg
    try:
        if hasattr(source, "seek"):
            source.seek(0)
        with av.open(source) as container:
            if container.duration and duration <= 0:
                duration = float(container.duration) / float(av.time_base)
            if not bitrate and container.bit_rate:
                bitrate = int(container.bit_rate // 1000)

            c_meta = {k.lower(): v for k, v in (container.metadata or {}).items()}
            if not title:
                title = c_meta.get("title", "").strip()
            if not artist:
                artist = (c_meta.get("artist") or c_meta.get("album_artist") or "").strip()
            if not album:
                album = c_meta.get("album", "").strip()
            if not track_number:
                track_number = c_meta.get("track", "").strip()

            if container.streams.audio:
                stream = container.streams.audio[0]
                ctx = stream.codec_context
                if ctx.name:
                    codec = ctx.name.upper()
                if not sample_rate and ctx.sample_rate:
                    sample_rate = int(ctx.sample_rate)
                if not channels and ctx.channels:
                    channels = int(ctx.channels)
                if not bitrate and ctx.bit_rate:
                    bitrate = int(ctx.bit_rate // 1000)
                if not bit_depth:
                    bit_depth = _extract_bit_depth(stream)
                if duration <= 0 and stream.duration and stream.time_base:
                    duration = float(stream.duration * stream.time_base)
    except Exception:
        pass

    if "/" in track_number:
        track_number = track_number.split("/", 1)[0].strip()

    if not bitrate and duration > 0 and file_size > 0:
        bitrate = int((file_size * 8) / (duration * 1000))

    return TrackInfo(
        path=path_str,
        title=title or p.stem,
        artist=artist,
        album=album,
        track_number=track_number,
        duration=max(0.0, duration),
        codec=codec,
        bitrate=max(0, bitrate),
        sample_rate=max(0, sample_rate),
        channels=max(0, channels),
        bit_depth=max(0, bit_depth),
    )


def read_track_info(file_path: str | Path) -> TrackInfo:
    """Read metadata tags and audio stream technical details from an audio file."""
    path_str = str(Path(file_path).resolve())
    p = Path(path_str)
    file_size = p.stat().st_size if p.is_file() else 0
    return _read_track_info_impl(path_str, path_str=path_str, display_name=path_str, file_size=file_size)


def read_track_info_from_stream(stream: Any, nrg_path: str, internal_path: str) -> TrackInfo:
    """Read metadata tags and stream specs from an audio file inside an .nrg Data track."""
    size = getattr(stream, "_byte_length", 0)
    return _read_track_info_impl(stream, path_str=nrg_path, display_name=internal_path, file_size=size)


def _extract_cover_from_source(source: Any) -> Optional[bytes]:
    try:
        if hasattr(source, "seek"):
            source.seek(0)
        audio = mutagen.File(source)
        if audio is not None:
            pics = getattr(audio, "pictures", None)
            if pics:
                return bytes(pics[0].data)

            tags = getattr(audio, "tags", None)
            if tags is not None:
                for key in list(tags.keys()):
                    if str(key).startswith("APIC"):
                        frame = tags[key]
                        data = getattr(frame, "data", None)
                        if data:
                            return bytes(data)

                if "covr" in tags and tags["covr"]:
                    return bytes(tags["covr"][0])

                if "metadata_block_picture" in tags and tags["metadata_block_picture"]:
                    raw = base64.b64decode(tags["metadata_block_picture"][0])
                    pic = Picture(raw)
                    return bytes(pic.data)

                for key in ("Cover Art (Front)", "Cover Art (Back)"):
                    if key in tags:
                        raw = bytes(tags[key].value)
                        sep = raw.find(b"\x00")
                        return raw[sep + 1 :] if sep != -1 else raw
    except Exception:
        pass
    return None


def extract_cover_art(file_path: str | Path) -> Optional[bytes]:
    """Extract embedded cover art bytes, falling back to folder cover images."""
    p = Path(file_path)
    embedded = _extract_cover_from_source(str(p))
    if embedded:
        return embedded

    try:
        parent = p.parent
        if parent.is_dir():
            for name in COVER_FILENAMES:
                candidate = parent / name
                if candidate.is_file():
                    return candidate.read_bytes()
    except Exception:
        pass

    return None


def extract_cover_art_for_track(track: TrackInfo) -> Optional[bytes]:
    """Extract cover art for either a regular file or an .nrg subsong track."""
    if track.subsong_type == "nrg_data":
        from src.nrg_reader import NrgSliceStream

        try:
            with NrgSliceStream(
                track.path,
                track_offset=track.byte_offset,
                file_lba=track.file_lba,
                byte_length=track.byte_length,
                sector_size=track.sector_size,
                sector_data_offset=track.sector_data_offset,
            ) as stream:
                embedded = _extract_cover_from_source(stream)
                if embedded:
                    return embedded
        except Exception:
            pass
    return extract_cover_art(track.path)
