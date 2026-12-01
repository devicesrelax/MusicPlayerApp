"""Tests for metadata reading and multi-format decoding support."""

from __future__ import annotations

from pathlib import Path

import av
import numpy as np
import pytest

from src.metadata import extract_cover_art, read_track_info


def _generate_audio_file(
    dest: Path,
    codec_name: str,
    sample_rate: int = 44100,
    duration_sec: float = 0.5,
    metadata: dict[str, str] | None = None,
) -> None:
    """Synthesize a real audio file using PyAV/FFmpeg."""
    total_samples = int(sample_rate * duration_sec)
    t = np.linspace(0, duration_sec, total_samples, endpoint=False, dtype=np.float32)
    sine = 0.25 * np.sin(2.0 * np.pi * 440.0 * t)
    stereo = np.stack([sine, sine], axis=0)  # (2, N)

    with av.open(str(dest), mode="w") as container:
        if metadata:
            for k, v in metadata.items():
                container.metadata[k] = v
        stream = container.add_stream(codec_name, rate=sample_rate)
        stream.layout = "stereo"
        fmt = "s16" if codec_name in ("pcm_s16le", "flac") else "fltp"
        if fmt == "s16":
            pcm = (np.stack([sine, sine], axis=1) * 32767.0).astype(np.int16)
            arr = pcm.reshape(1, -1)
        else:
            arr = stereo
        frame = av.AudioFrame.from_ndarray(arr, format=fmt, layout="stereo")
        frame.sample_rate = sample_rate
        for packet in stream.encode(frame):
            container.mux(packet)
        for packet in stream.encode(None):
            container.mux(packet)


@pytest.mark.parametrize(
    ("filename", "codec"),
    [
        ("sample.wav", "pcm_s16le"),
        ("sample.flac", "flac"),
        ("sample.mp3", "libmp3lame"),
        ("sample.m4a", "aac"),
    ],
)
def test_read_track_info_formats(tmp_path: Path, filename: str, codec: str) -> None:
    if codec not in av.codecs_available:
        pytest.skip(f"Encoder {codec} not available in this FFmpeg build")
    audio_path = tmp_path / filename
    _generate_audio_file(
        audio_path,
        codec,
        metadata={"title": "Test Song", "artist": "Test Artist", "album": "Test Album"},
    )
    info = read_track_info(audio_path)
    assert info.path == str(audio_path.resolve())
    assert info.sample_rate == 44100
    assert info.channels == 2
    assert info.duration > 0.2
    assert info.codec


def test_ape_decoder_available() -> None:
    assert "ape" in av.codecs_available


def test_extract_cover_art_fallback_folder_image(tmp_path: Path) -> None:
    audio_path = tmp_path / "track.wav"
    _generate_audio_file(audio_path, "pcm_s16le")
    cover_path = tmp_path / "cover.jpg"
    cover_bytes = b"\xff\xd8\xff\xe0FAKEJPEGDATA"
    cover_path.write_bytes(cover_bytes)

    assert extract_cover_art(audio_path) == cover_bytes
