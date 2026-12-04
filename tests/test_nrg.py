"""Tests for Nero (.nrg) Audio CD and Data CD (ISO 9660) parsing and playback."""

from __future__ import annotations

import struct
import threading
from pathlib import Path
from unittest.mock import patch

import numpy as np

from src.audio_engine import AudioEngine, PlaybackState
from src.models import PlaybackOrder
from src.nrg_reader import AUDIO_BYTES_PER_SEC, AUDIO_SECTOR_SIZE, read_nrg_tracks
from src.playlist_io import read_tracks_for_path
from tests.test_audio_engine import DummyOutputStream
from tests.test_metadata import _generate_audio_file


def _make_cdtx_pack(pack_type: int, track_no: int, text: bytes) -> bytes:
    payload = text[:12].ljust(12, b"\x00")
    return struct.pack(">BBBB", pack_type, track_no, 0, 0) + payload + b"\x00\x00"


def _build_audio_nrg_v2(dest: Path) -> None:
    """Create a synthetic NER5 (v2) Audio CD .nrg with 2 PCM tracks and CDTX metadata."""
    # 20 sectors (~0.26s) per track
    t1_pcm = (np.ones((AUDIO_SECTOR_SIZE * 20) // 2, dtype="<i2") * 500).tobytes()
    t2_pcm = (np.ones((AUDIO_SECTOR_SIZE * 25) // 2, dtype="<i2") * -500).tobytes()

    t1_start = 0
    t1_end = len(t1_pcm)
    t2_start = t1_end
    t2_end = t2_start + len(t2_pcm)
    chunk_table_offset = t2_end

    # DAOX header (22 bytes) + 2 x 42-byte entries
    daox_header = b"\x00" * 20 + struct.pack(">BB", 1, 2)
    entry1 = (b"\x00" * 12) + struct.pack(">HHHQQQ", 2352, 0x0700, 0, t1_start, t1_start, t1_end)
    entry2 = (b"\x00" * 12) + struct.pack(">HHHQQQ", 2352, 0x0700, 0, t2_start, t2_start, t2_end)
    daox_data = daox_header + entry1 + entry2

    cdtx_data = (
        _make_cdtx_pack(0x80, 0, b"Nero Album\x00")
        + _make_cdtx_pack(0x81, 0, b"Nero Band\x00")
        + _make_cdtx_pack(0x80, 1, b"Intro\x00")
        + _make_cdtx_pack(0x80, 2, b"Finale\x00")
    )

    chunks = (
        b"CDTX" + struct.pack(">I", len(cdtx_data)) + cdtx_data
        + b"DAOX" + struct.pack(">I", len(daox_data)) + daox_data
        + b"END!" + struct.pack(">I", 0)
    )
    footer = b"NER5" + struct.pack(">Q", chunk_table_offset)

    dest.write_bytes(t1_pcm + t2_pcm + chunks + footer)


def _iso_dir_record(name_bytes: bytes, lba: int, length: int, is_dir: bool) -> bytes:
    rec_len = 33 + len(name_bytes)
    if rec_len % 2 == 1:
        rec_len += 1
    rec = bytearray(rec_len)
    rec[0] = rec_len
    struct.pack_into("<I", rec, 2, lba)
    struct.pack_into("<I", rec, 10, length)
    rec[25] = 0x02 if is_dir else 0x00
    rec[32] = len(name_bytes)
    rec[33 : 33 + len(name_bytes)] = name_bytes
    return bytes(rec)


def _build_data_nrg_v2(dest: Path, audio_bytes: bytes, filename: bytes = b"SONG.FLAC;1") -> None:
    """Create a synthetic NER5 (v2) Data CD .nrg containing a minimal ISO 9660 filesystem."""
    # Layout (2048-byte sectors):
    # LBA 0..15: system area
    # LBA 16: PVD
    # LBA 17: Volume Descriptor Set Terminator
    # LBA 18: Root directory
    # LBA 19..: audio_bytes
    file_lba = 19
    file_sectors = (len(audio_bytes) + 2047) // 2048
    total_iso_size = (file_lba + file_sectors) * 2048

    root_entries = (
        _iso_dir_record(b"\x00", 18, 2048, is_dir=True)
        + _iso_dir_record(b"\x01", 18, 2048, is_dir=True)
        + _iso_dir_record(filename, file_lba, len(audio_bytes), is_dir=False)
    )
    root_sec = root_entries.ljust(2048, b"\x00")

    pvd = bytearray(2048)
    pvd[0] = 1
    pvd[1:6] = b"CD001"
    pvd[6] = 1
    # Root directory record at offset 156 (34 bytes)
    pvd[156 : 156 + 34] = _iso_dir_record(b"\x00", 18, 2048, is_dir=True)[:34]

    vd_term = bytearray(2048)
    vd_term[0] = 255
    vd_term[1:6] = b"CD001"
    vd_term[6] = 1

    iso_image = bytearray(total_iso_size)
    iso_image[16 * 2048 : 17 * 2048] = pvd
    iso_image[17 * 2048 : 18 * 2048] = vd_term
    iso_image[18 * 2048 : 19 * 2048] = root_sec
    iso_image[file_lba * 2048 : file_lba * 2048 + len(audio_bytes)] = audio_bytes

    chunk_table_offset = len(iso_image)
    daox_header = b"\x00" * 20 + struct.pack(">BB", 1, 1)
    entry1 = (b"\x00" * 12) + struct.pack(">HHHQQQ", 2048, 0x0000, 0, 0, 0, len(iso_image))
    daox_data = daox_header + entry1
    chunks = b"DAOX" + struct.pack(">I", len(daox_data)) + daox_data + b"END!" + struct.pack(">I", 0)
    footer = b"NER5" + struct.pack(">Q", chunk_table_offset)

    dest.write_bytes(bytes(iso_image) + chunks + footer)


def test_audio_nrg_parse_and_play(tmp_path: Path) -> None:
    nrg_path = tmp_path / "album.nrg"
    _build_audio_nrg_v2(nrg_path)

    tracks = read_tracks_for_path(nrg_path)
    assert len(tracks) == 2
    assert tracks[0].title == "Intro"
    assert tracks[0].artist == "Nero Band"
    assert tracks[0].album == "Nero Album"
    assert tracks[0].subsong_type == "nrg_audio"
    assert tracks[0].codec == "CDDA (NRG)"
    assert abs(tracks[0].duration - (20 * AUDIO_SECTOR_SIZE) / AUDIO_BYTES_PER_SEC) < 0.01
    assert tracks[1].title == "Finale"

    finished = threading.Event()
    errors: list[str] = []
    with patch("src.audio_engine.sd.OutputStream", DummyOutputStream):
        engine = AudioEngine(on_track_finished=finished.set, on_error=errors.append)
        engine.play_file(tracks[0].path, track=tracks[0])
        assert engine.state == PlaybackState.PLAYING

        outbuf = np.zeros((2048, 2), dtype=np.float32)
        for _ in range(80):
            if finished.is_set():
                break
            engine._audio_callback(outbuf, 2048, None, None)  # noqa: SLF001
            threading.Event().wait(0.01)

        assert not errors
        assert finished.wait(timeout=1.0)
        engine.close()


def test_data_nrg_iso9660_parse_and_play(tmp_path: Path) -> None:
    flac_path = tmp_path / "inner.flac"
    _generate_audio_file(flac_path, "flac", duration_sec=0.4)
    nrg_path = tmp_path / "data_disc.nrg"
    _build_data_nrg_v2(nrg_path, flac_path.read_bytes(), b"SONG.FLAC;1")

    tracks = read_nrg_tracks(nrg_path)
    assert len(tracks) == 1
    assert tracks[0].subsong_type == "nrg_data"
    assert tracks[0].internal_path == "SONG.FLAC"
    assert tracks[0].sample_rate == 44100
    assert tracks[0].duration > 0.2

    finished = threading.Event()
    errors: list[str] = []
    with patch("src.audio_engine.sd.OutputStream", DummyOutputStream):
        engine = AudioEngine(on_track_finished=finished.set, on_error=errors.append)
        engine.play_file(tracks[0].path, track=tracks[0])
        outbuf = np.zeros((2048, 2), dtype=np.float32)
        for _ in range(80):
            if finished.is_set():
                break
            engine._audio_callback(outbuf, 2048, None, None)  # noqa: SLF001
            threading.Event().wait(0.01)

        assert not errors
        assert finished.wait(timeout=1.0)
        engine.close()


def test_nrg_v1_etnf_audio(tmp_path: Path) -> None:
    """Verify legacy NRG v1 (NERO + ETNF) 32-bit offset Audio CD image parsing."""
    pcm = b"\x00\x01" * ((AUDIO_SECTOR_SIZE * 10) // 2)
    etnf = struct.pack(">IIII", 0, len(pcm), 7, 0) + (b"\x00" * 4)
    chunks = b"ETNF" + struct.pack(">I", len(etnf)) + etnf + b"END!" + struct.pack(">I", 0)
    footer = b"NERO" + struct.pack(">I", len(pcm))
    nrg_path = tmp_path / "legacy.nrg"
    nrg_path.write_bytes(pcm + chunks + footer)

    tracks = read_nrg_tracks(nrg_path)
    assert len(tracks) == 1
    assert tracks[0].subsong_type == "nrg_audio"
    assert tracks[0].byte_length == len(pcm)
