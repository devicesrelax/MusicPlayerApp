"""Pure-Python parser and stream reader for Nero Burning ROM (.nrg) Audio & Data CD/DVD images."""

from __future__ import annotations

import io
import struct
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO, Optional

from src.models import SUPPORTED_EXTENSIONS, TrackInfo

AUDIO_SECTOR_SIZE = 2352
AUDIO_SAMPLE_RATE = 44100
AUDIO_CHANNELS = 2
AUDIO_BIT_DEPTH = 16
AUDIO_BYTES_PER_SEC = AUDIO_SAMPLE_RATE * AUDIO_CHANNELS * (AUDIO_BIT_DEPTH // 8)  # 176400


@dataclass
class _NrgRawTrack:
    track_number: int
    is_audio: bool
    byte_offset: int
    byte_length: int
    sector_size: int
    sector_data_offset: int = 0


class NrgSliceStream(io.RawIOBase):
    """Seekable file-like view over a file inside an .nrg Data CD/DVD track."""

    def __init__(
        self,
        nrg_path: str | Path,
        track_offset: int,
        file_lba: int,
        byte_length: int,
        sector_size: int = 2048,
        sector_data_offset: int = 0,
    ) -> None:
        super().__init__()
        self._fp: BinaryIO = open(nrg_path, "rb")
        self._track_offset = track_offset
        self._file_lba = file_lba
        self._byte_length = max(0, byte_length)
        self._sector_size = sector_size
        self._sector_data_offset = sector_data_offset
        self._pos = 0

    def readable(self) -> bool:
        return True

    def seekable(self) -> bool:
        return True

    def tell(self) -> int:
        return self._pos

    def seek(self, offset: int, whence: int = io.SEEK_SET) -> int:
        if whence == io.SEEK_SET:
            target = offset
        elif whence == io.SEEK_CUR:
            target = self._pos + offset
        elif whence == io.SEEK_END:
            target = self._byte_length + offset
        else:
            raise ValueError(f"Unsupported whence: {whence}")
        self._pos = max(0, target)
        return self._pos

    def read(self, size: int = -1) -> bytes:
        if self._pos >= self._byte_length:
            return b""
        remaining = self._byte_length - self._pos
        to_read = remaining if (size is None or size < 0) else min(size, remaining)
        if to_read <= 0:
            return b""

        # Fast path for contiguous 2048-byte user-data sectors
        if self._sector_size == 2048 and self._sector_data_offset == 0:
            abs_pos = self._track_offset + self._file_lba * 2048 + self._pos
            self._fp.seek(abs_pos)
            data = self._fp.read(to_read)
            self._pos += len(data)
            return data

        # Sector-by-sector read for raw 2352/2336-byte data sectors
        out = bytearray()
        while len(out) < to_read:
            cur = self._pos + len(out)
            sec_idx, sec_off = divmod(cur, 2048)
            abs_sec = self._track_offset + (self._file_lba + sec_idx) * self._sector_size + self._sector_data_offset + sec_off
            chunk_len = min(2048 - sec_off, to_read - len(out))
            self._fp.seek(abs_sec)
            chunk = self._fp.read(chunk_len)
            if not chunk:
                break
            out.extend(chunk)
        self._pos += len(out)
        return bytes(out)

    def readinto(self, b) -> int:
        data = self.read(len(b))
        n = len(data)
        b[:n] = data
        return n

    def close(self) -> None:
        if not self.closed:
            try:
                self._fp.close()
            finally:
                super().close()


def _find_chunk_table_offset(fp: BinaryIO, file_size: int) -> Optional[int]:
    if file_size >= 12:
        fp.seek(file_size - 12)
        tail12 = fp.read(12)
        if tail12[:4] == b"NER5":
            return struct.unpack(">Q", tail12[4:12])[0]
    if file_size >= 8:
        fp.seek(file_size - 8)
        tail8 = fp.read(8)
        if tail8[:4] == b"NERO":
            return struct.unpack(">I", tail8[4:8])[0]
    return None


def _parse_chunks(fp: BinaryIO, start_offset: int, file_size: int) -> list[tuple[bytes, bytes]]:
    chunks: list[tuple[bytes, bytes]] = []
    pos = start_offset
    while 0 <= pos <= file_size - 8:
        fp.seek(pos)
        hdr = fp.read(8)
        if len(hdr) < 8:
            break
        cid, csize = hdr[:4], struct.unpack(">I", hdr[4:8])[0]
        if cid == b"END!":
            break
        if csize > file_size:
            break
        data = fp.read(csize)
        chunks.append((cid, data))
        pos += 8 + csize
    return chunks


def _parse_cd_text(cdtx_data: bytes) -> tuple[str, str, dict[int, tuple[str, str]]]:
    """Parse CDTX CD-Text packs into (album_title, album_artist, {track_no: (title, artist)})."""
    titles_raw: dict[int, bytearray] = {}
    artists_raw: dict[int, bytearray] = {}

    for off in range(0, len(cdtx_data) - 17, 18):
        pack = cdtx_data[off : off + 18]
        pack_type = pack[0]
        track_no = pack[1]
        if pack_type not in (0x80, 0x81):
            continue
        target_map = titles_raw if pack_type == 0x80 else artists_raw
        payload = pack[4:16]
        cur_track = track_no
        for byte in payload:
            if byte == 0:
                cur_track += 1
            else:
                target_map.setdefault(cur_track, bytearray()).append(byte)

    def _decode(b: Optional[bytearray]) -> str:
        if not b:
            return ""
        try:
            return b.decode("utf-8").strip()
        except UnicodeDecodeError:
            return b.decode("cp1252", errors="replace").strip()

    album_title = _decode(titles_raw.get(0))
    album_artist = _decode(artists_raw.get(0))
    per_track: dict[int, tuple[str, str]] = {}
    for tno in set(titles_raw.keys()) | set(artists_raw.keys()):
        if tno > 0:
            per_track[tno] = (_decode(titles_raw.get(tno)), _decode(artists_raw.get(tno)))
    return album_title, album_artist, per_track


def _is_dao_audio(sector_size: int, mode: int) -> tuple[bool, int]:
    """Return (is_audio, sector_data_offset) for DAOX/DAOI track entry."""
    mode_hi = (mode >> 8) & 0xFF
    if sector_size == 2352 and mode_hi == 0x07:
        return True, 0
    if sector_size == 2352:
        # Mode 1 (0x03/0x00) uses 16-byte sync/header; Mode 2 XA (0x05/0x06) uses 24-byte header
        return False, (24 if mode_hi in (0x05, 0x06) else 16)
    return False, 0


def _parse_dao_chunk(data: bytes, is_v2: bool) -> list[_NrgRawTrack]:
    if len(data) < 22:
        return []
    first_track = data[20]
    last_track = data[21]
    entry_size = 42 if is_v2 else 30
    pos = 22
    tracks: list[_NrgRawTrack] = []
    for tno in range(first_track, last_track + 1):
        if pos + entry_size > len(data):
            break
        entry = data[pos : pos + entry_size]
        pos += entry_size
        sector_size, mode = struct.unpack(">HH", entry[12:16])
        if is_v2:
            _pregap, start_off, end_off = struct.unpack(">QQQ", entry[18:42])
        else:
            _pregap, start_off, end_off = struct.unpack(">III", entry[18:30])
        is_audio, data_off = _is_dao_audio(sector_size, mode)
        length = max(0, end_off - start_off)
        if length > 0:
            tracks.append(
                _NrgRawTrack(
                    track_number=tno,
                    is_audio=is_audio,
                    byte_offset=start_off,
                    byte_length=length,
                    sector_size=sector_size or 2048,
                    sector_data_offset=data_off,
                )
            )
    return tracks


def _parse_etn_chunk(data: bytes, is_v2: bool) -> list[_NrgRawTrack]:
    entry_size = 32 if is_v2 else 20
    tracks: list[_NrgRawTrack] = []
    for idx, pos in enumerate(range(0, len(data) - entry_size + 1, entry_size), start=1):
        entry = data[pos : pos + entry_size]
        if is_v2:
            offset, length, mode = struct.unpack(">QQI", entry[:20])
        else:
            offset, length, mode = struct.unpack(">III", entry[:12])
        is_audio = mode == 7
        sector_size = 2352 if is_audio else (2336 if mode == 3 else 2048)
        data_off = 8 if mode == 3 else 0
        if length > 0:
            tracks.append(
                _NrgRawTrack(
                    track_number=idx,
                    is_audio=is_audio,
                    byte_offset=offset,
                    byte_length=length,
                    sector_size=sector_size,
                    sector_data_offset=data_off,
                )
            )
    return tracks


def _bcd_to_int(b: int) -> int:
    return ((b >> 4) * 10) + (b & 0x0F)


def _parse_cues_fallback(data: bytes, file_size: int) -> list[_NrgRawTrack]:
    """Fallback parser using CUEX/CUES when DAOX/DAOI/ETN2/ETNF are absent."""
    track_starts: list[tuple[int, int, bool]] = []
    for pos in range(0, len(data) - 7, 8):
        mode, track_bcd, index_bcd, _pad, lba = struct.unpack(">BBBBi", data[pos : pos + 8])
        tno = _bcd_to_int(track_bcd)
        idx = _bcd_to_int(index_bcd)
        if 1 <= tno <= 99 and idx == 1 and lba >= 0:
            is_audio = (mode & 0x40) == 0
            track_starts.append((tno, lba * AUDIO_SECTOR_SIZE, is_audio))

    tracks: list[_NrgRawTrack] = []
    for i, (tno, start_off, is_audio) in enumerate(track_starts):
        end_off = track_starts[i + 1][1] if i + 1 < len(track_starts) else file_size
        length = max(0, end_off - start_off)
        if length > 0:
            tracks.append(
                _NrgRawTrack(
                    track_number=tno,
                    is_audio=is_audio,
                    byte_offset=start_off,
                    byte_length=length,
                    sector_size=AUDIO_SECTOR_SIZE,
                    sector_data_offset=0 if is_audio else 16,
                )
            )
    return tracks


def _scan_iso9660_audio_files(
    nrg_path: Path, track: _NrgRawTrack
) -> list[tuple[str, int, int]]:
    """Scan an ISO 9660 / Joliet filesystem inside a data track for supported audio files."""
    with open(nrg_path, "rb") as fp:
        def read_user_sector(lba: int) -> bytes:
            abs_pos = track.byte_offset + lba * track.sector_size + track.sector_data_offset
            fp.seek(abs_pos)
            return fp.read(2048)

        root_lba: Optional[int] = None
        root_len: int = 0
        is_joliet = False

        # Scan Volume Descriptors starting at LBA 16; prefer Joliet SVD (type 2) over PVD (type 1)
        for lba in range(16, 48):
            sec = read_user_sector(lba)
            if len(sec) < 200 or sec[1:6] != b"CD001":
                break
            vtype = sec[0]
            if vtype == 255:
                break
            if vtype == 1 and root_lba is None:
                root_lba = struct.unpack("<I", sec[156 + 2 : 156 + 6])[0]
                root_len = struct.unpack("<I", sec[156 + 10 : 156 + 14])[0]
            elif vtype == 2:
                esc = sec[88:91]
                if esc in (b"%/@", b"%/C", b"%/E"):
                    root_lba = struct.unpack("<I", sec[156 + 2 : 156 + 6])[0]
                    root_len = struct.unpack("<I", sec[156 + 10 : 156 + 14])[0]
                    is_joliet = True
                    break

        if root_lba is None or root_len <= 0:
            return []

        results: list[tuple[str, int, int]] = []
        visited_dirs: set[int] = set()

        def walk_dir(dir_lba: int, dir_len: int, prefix: str) -> None:
            if dir_lba in visited_dirs or dir_len <= 0:
                return
            visited_dirs.add(dir_lba)

            sectors_needed = (dir_len + 2047) // 2048
            buf = b"".join(read_user_sector(dir_lba + i) for i in range(sectors_needed))[:dir_len]

            pos = 0
            while pos < len(buf):
                rec_len = buf[pos]
                if rec_len == 0:
                    # Advance to next 2048-byte sector boundary
                    next_sec = ((pos // 2048) + 1) * 2048
                    if next_sec >= len(buf):
                        break
                    pos = next_sec
                    continue
                if pos + 33 > len(buf) or pos + rec_len > len(buf):
                    break

                extent_lba = struct.unpack("<I", buf[pos + 2 : pos + 6])[0]
                data_len = struct.unpack("<I", buf[pos + 10 : pos + 14])[0]
                flags = buf[pos + 25]
                name_len = buf[pos + 32]
                raw_name = buf[pos + 33 : pos + 33 + name_len]
                pos += rec_len

                if raw_name in (b"\x00", b"\x01"):
                    continue

                if is_joliet:
                    name = raw_name.decode("utf-16-be", errors="replace")
                else:
                    name = raw_name.decode("latin-1", errors="replace")
                if ";" in name:
                    name = name.rsplit(";", 1)[0]
                name = name.rstrip(".")

                rel_path = f"{prefix}/{name}" if prefix else name
                if flags & 0x02:
                    walk_dir(extent_lba, data_len, rel_path)
                else:
                    ext = Path(name).suffix.lower()
                    if ext in SUPPORTED_EXTENSIONS and ext != ".nrg" and data_len > 0:
                        results.append((rel_path, extent_lba, data_len))

        walk_dir(root_lba, root_len, "")
        return results


def read_nrg_tracks(nrg_path: str | Path) -> list[TrackInfo]:
    """Parse an .nrg disc image into TrackInfo entries (Audio CD tracks and/or Data CD audio files)."""
    p = Path(nrg_path).resolve()
    if not p.is_file():
        return []
    file_size = p.stat().st_size

    with open(p, "rb") as fp:
        chunk_offset = _find_chunk_table_offset(fp, file_size)
        if chunk_offset is None or chunk_offset >= file_size:
            return []
        chunks = _parse_chunks(fp, chunk_offset, file_size)

    raw_tracks: list[_NrgRawTrack] = []
    album_title = p.stem
    album_artist = ""
    cd_text_tracks: dict[int, tuple[str, str]] = {}

    for cid, data in chunks:
        if cid == b"CDTX":
            a_title, a_artist, t_map = _parse_cd_text(data)
            if a_title:
                album_title = a_title
            if a_artist:
                album_artist = a_artist
            cd_text_tracks.update(t_map)
        elif cid == b"DAOX" and not raw_tracks:
            raw_tracks = _parse_dao_chunk(data, is_v2=True)
        elif cid == b"DAOI" and not raw_tracks:
            raw_tracks = _parse_dao_chunk(data, is_v2=False)
        elif cid == b"ETN2" and not raw_tracks:
            raw_tracks = _parse_etn_chunk(data, is_v2=True)
        elif cid == b"ETNF" and not raw_tracks:
            raw_tracks = _parse_etn_chunk(data, is_v2=False)

    if not raw_tracks:
        for cid, data in chunks:
            if cid in (b"CUEX", b"CUES"):
                raw_tracks = _parse_cues_fallback(data, chunk_offset)
                if raw_tracks:
                    break

    # Late import avoids circular dependency with metadata.py
    from src.metadata import read_track_info_from_stream

    result: list[TrackInfo] = []
    for raw in raw_tracks:
        if raw.is_audio:
            t_title, t_artist = cd_text_tracks.get(raw.track_number, ("", ""))
            dur = raw.byte_length / float(AUDIO_BYTES_PER_SEC)
            result.append(
                TrackInfo(
                    path=str(p),
                    title=t_title or f"Track {raw.track_number:02d}",
                    artist=t_artist or album_artist,
                    album=album_title,
                    track_number=f"{raw.track_number:02d}",
                    duration=dur,
                    codec="CDDA (NRG)",
                    bitrate=1411,
                    sample_rate=AUDIO_SAMPLE_RATE,
                    channels=AUDIO_CHANNELS,
                    bit_depth=AUDIO_BIT_DEPTH,
                    subsong_type="nrg_audio",
                    byte_offset=raw.byte_offset,
                    byte_length=raw.byte_length,
                    sector_size=raw.sector_size,
                    sector_data_offset=0,
                )
            )
        else:
            iso_files = _scan_iso9660_audio_files(p, raw)
            for rel_path, file_lba, file_len in iso_files:
                stream = NrgSliceStream(
                    p,
                    track_offset=raw.byte_offset,
                    file_lba=file_lba,
                    byte_length=file_len,
                    sector_size=raw.sector_size,
                    sector_data_offset=raw.sector_data_offset,
                )
                try:
                    info = read_track_info_from_stream(stream, nrg_path=str(p), internal_path=rel_path)
                finally:
                    stream.close()
                info.subsong_type = "nrg_data"
                info.internal_path = rel_path
                info.byte_offset = raw.byte_offset
                info.byte_length = file_len
                info.file_lba = file_lba
                info.sector_size = raw.sector_size
                info.sector_data_offset = raw.sector_data_offset
                result.append(info)

    return result
