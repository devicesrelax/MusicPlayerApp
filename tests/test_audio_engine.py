"""Tests for AudioEngine decoding, resampling, callback buffering, and state machine."""

from __future__ import annotations

import threading
from pathlib import Path
from unittest.mock import patch

import av
import numpy as np
import pytest

from src.audio_engine import AudioEngine, PlaybackState, _frame_to_float32_array
from tests.test_metadata import _generate_audio_file


class DummyOutputStream:
    """Headless stand-in for sounddevice.OutputStream during automated tests."""

    def __init__(self, samplerate, channels, dtype, blocksize, callback) -> None:
        self.samplerate = samplerate
        self.channels = channels
        self.dtype = dtype
        self.blocksize = blocksize
        self.callback = callback
        self.active = False

    def start(self) -> None:
        self.active = True

    def stop(self) -> None:
        self.active = False

    def close(self) -> None:
        self.active = False


def _write_wav(dest: Path, duration_sec: float = 0.6, sample_rate: int = 44100) -> None:
    total = int(duration_sec * sample_rate)
    t = np.linspace(0, duration_sec, total, endpoint=False, dtype=np.float32)
    sine = (0.3 * np.sin(2.0 * np.pi * 440.0 * t) * 32767.0).astype(np.int16)
    stereo = np.stack([sine, sine], axis=1).reshape(1, -1)

    with av.open(str(dest), mode="w") as container:
        stream = container.add_stream("pcm_s16le", rate=sample_rate)
        stream.layout = "stereo"
        frame = av.AudioFrame.from_ndarray(stereo, format="s16", layout="stereo")
        frame.sample_rate = sample_rate
        for packet in stream.encode(frame):
            container.mux(packet)
        for packet in stream.encode(None):
            container.mux(packet)


def test_frame_to_float32_array_shapes() -> None:
    data = np.zeros((1, 1024 * 2), dtype=np.float32)
    frame = av.AudioFrame.from_ndarray(data, format="flt", layout="stereo")
    out = _frame_to_float32_array(frame, 2)
    assert out.shape == (1024, 2)
    assert out.dtype == np.float32


def test_engine_play_pause_seek_and_eof(tmp_path: Path) -> None:
    wav_path = tmp_path / "tone.wav"
    _write_wav(wav_path, duration_sec=0.5)

    finished_event = threading.Event()
    errors: list[str] = []

    with patch("src.audio_engine.sd.OutputStream", DummyOutputStream):
        engine = AudioEngine(
            on_track_finished=finished_event.set,
            on_error=errors.append,
        )
        engine.volume = 0.5
        engine.play_file(str(wav_path))
        assert engine.state == PlaybackState.PLAYING
        assert engine.duration > 0.3

        # Pump audio callback until EOF is signaled
        outbuf = np.zeros((2048, 2), dtype=np.float32)
        for _ in range(100):
            if finished_event.is_set():
                break
            engine._audio_callback(outbuf, 2048, None, None)  # noqa: SLF001
            threading.Event().wait(0.01)

        assert not errors
        assert finished_event.wait(timeout=1.0)
        assert engine.state == PlaybackState.STOPPED

        # Test pause / resume / seek
        engine.play_file(str(wav_path))
        engine.pause()
        assert engine.state == PlaybackState.PAUSED
        engine.seek(0.25)
        assert engine.state == PlaybackState.PAUSED
        assert abs(engine.position - 0.25) < 0.05
        engine.resume()
        assert engine.state == PlaybackState.PLAYING
        engine.close()


@pytest.mark.parametrize(
    ("filename", "codec"),
    [
        ("tone.flac", "flac"),
        ("tone.mp3", "libmp3lame"),
        ("tone.m4a", "aac"),
    ],
)
def test_engine_decodes_compressed_formats(tmp_path: Path, filename: str, codec: str) -> None:
    if codec not in av.codecs_available:
        pytest.skip(f"Encoder {codec} not available")
    path = tmp_path / filename
    _generate_audio_file(path, codec, duration_sec=0.4)

    finished = threading.Event()
    errors: list[str] = []
    with patch("src.audio_engine.sd.OutputStream", DummyOutputStream):
        engine = AudioEngine(on_track_finished=finished.set, on_error=errors.append)
        engine.play_file(str(path))
        outbuf = np.zeros((2048, 2), dtype=np.float32)
        for _ in range(100):
            if finished.is_set():
                break
            engine._audio_callback(outbuf, 2048, None, None)  # noqa: SLF001
            threading.Event().wait(0.01)
        assert not errors
        assert finished.wait(timeout=1.0)
        engine.close()
