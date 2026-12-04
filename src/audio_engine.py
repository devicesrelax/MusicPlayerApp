"""Audio decoding (PyAV/FFmpeg) and playback engine (sounddevice/PortAudio)."""

from __future__ import annotations

import queue
import threading
from enum import Enum
from pathlib import Path
from typing import Callable, Optional

import av
import numpy as np
import sounddevice as sd

from src.models import TrackInfo
from src.nrg_reader import AUDIO_BYTES_PER_SEC, AUDIO_CHANNELS, AUDIO_SAMPLE_RATE, NrgSliceStream


class PlaybackState(str, Enum):
    STOPPED = "stopped"
    PLAYING = "playing"
    PAUSED = "paused"


def _frame_to_float32_array(frame: av.AudioFrame, channels: int) -> np.ndarray:
    """Convert a resampled PyAV AudioFrame into contiguous float32 (samples, channels)."""
    arr = frame.to_ndarray()
    if arr.ndim == 1:
        arr = arr.reshape(-1, channels)
    elif arr.ndim == 2:
        if arr.shape[0] == 1 and channels > 1:
            arr = arr.reshape(-1, channels)
        elif arr.shape[0] == channels and arr.shape[1] != channels:
            arr = arr.T
        elif arr.shape[1] != channels:
            arr = arr.reshape(-1, channels)
    return np.ascontiguousarray(arr, dtype=np.float32)


class AudioEngine:
    """Thread-safe audio playback engine supporting MP3, FLAC, APE, WAV, AAC, and more."""

    def __init__(
        self,
        on_track_finished: Optional[Callable[[], None]] = None,
        on_error: Optional[Callable[[str], None]] = None,
    ) -> None:
        self._on_track_finished = on_track_finished
        self._on_error = on_error

        self._lock = threading.RLock()
        self._state = PlaybackState.STOPPED
        self._volume = 0.8
        self._muted = False

        self._current_path: Optional[str] = None
        self._current_track: Optional[TrackInfo] = None
        self._duration = 0.0
        self._sample_rate = 44100
        self._channels = 2

        self._generation = 0
        self._stop_decoder = threading.Event()
        self._decoder_thread: Optional[threading.Thread] = None

        self._pcm_queue: queue.Queue[Optional[np.ndarray]] = queue.Queue(maxsize=48)
        self._callback_chunk: Optional[np.ndarray] = None
        self._callback_offset = 0
        self._flush_requested = False

        self._played_samples = 0
        self._eof_notified_gen = -1

        self._stream: Optional[sd.OutputStream] = None

    @property
    def state(self) -> PlaybackState:
        with self._lock:
            return self._state

    @property
    def current_path(self) -> Optional[str]:
        with self._lock:
            return self._current_path

    @property
    def duration(self) -> float:
        with self._lock:
            return self._duration

    @property
    def position(self) -> float:
        with self._lock:
            if self._sample_rate <= 0:
                return 0.0
            pos = self._played_samples / float(self._sample_rate)
            if self._duration > 0:
                return min(pos, self._duration)
            return max(0.0, pos)

    @property
    def volume(self) -> float:
        with self._lock:
            return self._volume

    @volume.setter
    def volume(self, value: float) -> None:
        with self._lock:
            self._volume = max(0.0, min(1.0, float(value)))

    @property
    def muted(self) -> bool:
        with self._lock:
            return self._muted

    @muted.setter
    def muted(self, value: bool) -> None:
        with self._lock:
            self._muted = bool(value)

    def play_file(
        self,
        path: str,
        start_pos: float = 0.0,
        duration_hint: float = 0.0,
        track: Optional[TrackInfo] = None,
    ) -> None:
        """Load an audio file (or .nrg subsong track) and start playback from start_pos seconds."""
        resolved = str(Path(path).resolve())
        if not Path(resolved).is_file():
            if self._on_error:
                self._on_error(f"File not found: {path}")
            return

        subsong_type = track.subsong_type if track is not None else ""

        # Probe stream properties quickly before starting output stream
        try:
            if subsong_type == "nrg_audio" and track is not None:
                sr = AUDIO_SAMPLE_RATE
                ch = AUDIO_CHANNELS
                dur = track.byte_length / float(AUDIO_BYTES_PER_SEC)
            elif subsong_type == "nrg_data" and track is not None:
                with NrgSliceStream(
                    resolved,
                    track_offset=track.byte_offset,
                    file_lba=track.file_lba,
                    byte_length=track.byte_length,
                    sector_size=track.sector_size,
                    sector_data_offset=track.sector_data_offset,
                ) as slice_stream:
                    with av.open(slice_stream) as container:
                        if not container.streams.audio:
                            raise ValueError("No audio stream found in NRG file.")
                        stream = container.streams.audio[0]
                        sr = int(stream.sample_rate or 44100)
                        ch = min(max(int(stream.channels or 2), 1), 2)
                        dur = duration_hint
                        if container.duration:
                            dur = float(container.duration) / float(av.time_base)
                        elif stream.duration and stream.time_base:
                            dur = float(stream.duration * stream.time_base)
            else:
                with av.open(resolved) as container:
                    if not container.streams.audio:
                        raise ValueError("No audio stream found in file.")
                    stream = container.streams.audio[0]
                    sr = int(stream.sample_rate or 44100)
                    ch = min(max(int(stream.channels or 2), 1), 2)
                    dur = duration_hint
                    if container.duration:
                        dur = float(container.duration) / float(av.time_base)
                    elif stream.duration and stream.time_base:
                        dur = float(stream.duration * stream.time_base)
        except Exception as exc:
            if self._on_error:
                self._on_error(f"Cannot open audio file '{Path(path).name}': {exc}")
            return

        self._stop_worker()

        with self._lock:
            self._generation += 1
            gen = self._generation
            self._current_path = resolved
            self._current_track = track
            self._duration = max(0.0, dur)
            start_pos = max(0.0, min(start_pos, self._duration)) if self._duration > 0 else max(0.0, start_pos)
            self._played_samples = int(start_pos * sr)
            self._eof_notified_gen = -1

            recreate_stream = (
                self._stream is None
                or not self._stream.active
                or self._sample_rate != sr
                or self._channels != ch
            )
            self._sample_rate = sr
            self._channels = ch
            self._state = PlaybackState.PLAYING

        if recreate_stream:
            self._close_stream()
            self._open_stream(sr, ch)
        else:
            self._flush_audio_buffers()

        self._start_worker(resolved, start_pos, sr, ch, gen, track)

    def pause(self) -> None:
        """Pause playback while keeping current position."""
        with self._lock:
            if self._state == PlaybackState.PLAYING:
                self._state = PlaybackState.PAUSED

    def resume(self) -> None:
        """Resume paused playback."""
        with self._lock:
            if self._state == PlaybackState.PAUSED and self._current_path:
                self._state = PlaybackState.PLAYING

    def toggle_pause(self) -> None:
        """Toggle between PLAYING and PAUSED."""
        with self._lock:
            if self._state == PlaybackState.PLAYING:
                self._state = PlaybackState.PAUSED
            elif self._state == PlaybackState.PAUSED and self._current_path:
                self._state = PlaybackState.PLAYING

    def seek(self, seconds: float) -> None:
        """Seek to a timestamp in seconds while preserving play/pause state."""
        with self._lock:
            if not self._current_path or self._state == PlaybackState.STOPPED:
                return
            was_paused = self._state == PlaybackState.PAUSED
            path = self._current_path
            track = self._current_track
            sr = self._sample_rate
            ch = self._channels
            dur = self._duration

        target = max(0.0, min(seconds, dur)) if dur > 0 else max(0.0, seconds)
        self._stop_worker()

        with self._lock:
            self._generation += 1
            gen = self._generation
            self._played_samples = int(target * sr)
            self._eof_notified_gen = -1
            self._state = PlaybackState.PAUSED if was_paused else PlaybackState.PLAYING

        self._flush_audio_buffers()
        self._start_worker(path, target, sr, ch, gen, track)

    def stop(self) -> None:
        """Stop playback and release stream resources."""
        self._stop_worker()
        with self._lock:
            self._generation += 1
            self._state = PlaybackState.STOPPED
            self._played_samples = 0
        self._flush_audio_buffers()
        self._close_stream()

    def close(self) -> None:
        """Clean shutdown for application exit."""
        self.stop()

    def _open_stream(self, sample_rate: int, channels: int) -> None:
        self._flush_audio_buffers()
        self._stream = sd.OutputStream(
            samplerate=sample_rate,
            channels=channels,
            dtype="float32",
            blocksize=2048,
            callback=self._audio_callback,
        )
        self._stream.start()

    def _close_stream(self) -> None:
        stream = self._stream
        self._stream = None
        if stream is not None:
            try:
                stream.stop()
                stream.close()
            except Exception:
                pass

    def _flush_audio_buffers(self) -> None:
        self._flush_requested = True
        while True:
            try:
                self._pcm_queue.get_nowait()
            except queue.Empty:
                break

    def _stop_worker(self) -> None:
        self._stop_decoder.set()
        thread = self._decoder_thread
        if thread is not None and thread.is_alive() and thread is not threading.current_thread():
            thread.join(timeout=1.5)
        self._decoder_thread = None

    def _start_worker(
        self,
        path: str,
        start_pos: float,
        sr: int,
        ch: int,
        gen: int,
        track: Optional[TrackInfo] = None,
    ) -> None:
        self._stop_decoder.clear()
        self._decoder_thread = threading.Thread(
            target=self._decode_loop,
            args=(path, start_pos, sr, ch, gen, track),
            daemon=True,
            name=f"AudioDecoder-{gen}",
        )
        self._decoder_thread.start()

    def _decode_nrg_audio(self, path: str, start_pos: float, track: TrackInfo) -> None:
        """Stream raw 44.1kHz 16-bit stereo PCM from an Audio CD .nrg track."""
        frame_bytes = 4  # 2 channels * 2 bytes
        skip_bytes = (int(start_pos * AUDIO_SAMPLE_RATE) * frame_bytes)
        skip_bytes = min(skip_bytes, track.byte_length)
        remaining = track.byte_length - skip_bytes
        read_pos = track.byte_offset + skip_bytes

        block_bytes = 4096 * frame_bytes  # 4096 stereo frames per chunk
        with open(path, "rb") as fp:
            fp.seek(read_pos)
            while remaining > 0 and not self._stop_decoder.is_set():
                to_read = min(block_bytes, remaining)
                raw = fp.read(to_read)
                if not raw:
                    break
                usable = (len(raw) // frame_bytes) * frame_bytes
                if usable > 0:
                    pcm = np.frombuffer(raw[:usable], dtype="<i2").reshape(-1, AUDIO_CHANNELS)
                    chunk = np.ascontiguousarray(pcm.astype(np.float32) / 32768.0)
                    self._put_chunk(chunk)
                remaining -= len(raw)

        while not self._stop_decoder.is_set():
            try:
                self._pcm_queue.put(None, timeout=0.1)
                break
            except queue.Full:
                continue

    def _decode_loop(
        self,
        path: str,
        start_pos: float,
        sr: int,
        ch: int,
        gen: int,
        track: Optional[TrackInfo] = None,
    ) -> None:
        if track is not None and track.subsong_type == "nrg_audio":
            try:
                self._decode_nrg_audio(path, start_pos, track)
            except Exception as exc:
                if not self._stop_decoder.is_set() and self._on_error:
                    self._on_error(f"Decode error ({Path(path).name}): {exc}")
            return

        layout = "stereo" if ch >= 2 else "mono"
        resampler = av.AudioResampler(format="flt", layout=layout, rate=sr)
        slice_stream: Optional[NrgSliceStream] = None
        try:
            if track is not None and track.subsong_type == "nrg_data":
                slice_stream = NrgSliceStream(
                    path,
                    track_offset=track.byte_offset,
                    file_lba=track.file_lba,
                    byte_length=track.byte_length,
                    sector_size=track.sector_size,
                    sector_data_offset=track.sector_data_offset,
                )
                av_source = slice_stream
            else:
                av_source = path

            with av.open(av_source) as container:
                stream = container.streams.audio[0]
                if start_pos > 0.05 and stream.time_base is not None:
                    ts = int(start_pos / float(stream.time_base))
                    try:
                        container.seek(ts, stream=stream, backward=True, any_frame=False)
                    except Exception:
                        pass

                for packet in container.demux(stream):
                    if self._stop_decoder.is_set():
                        return
                    try:
                        frames = packet.decode()
                    except (av.EOFError, av.error.InvalidDataError):
                        continue
                    for frame in frames:
                        if self._stop_decoder.is_set():
                            return
                        if start_pos > 0.05 and frame.pts is not None and stream.time_base is not None:
                            frame_sec = float(frame.pts * stream.time_base)
                            if frame_sec + 0.02 < start_pos:
                                continue
                        for resampled in resampler.resample(frame):
                            chunk = _frame_to_float32_array(resampled, ch)
                            if chunk.size == 0:
                                continue
                            self._put_chunk(chunk)
                            if self._stop_decoder.is_set():
                                return

                # Flush decoder & resampler at EOF
                try:
                    for frame in stream.decode(None):
                        if self._stop_decoder.is_set():
                            return
                        for resampled in resampler.resample(frame):
                            chunk = _frame_to_float32_array(resampled, ch)
                            if chunk.size > 0:
                                self._put_chunk(chunk)
                except av.EOFError:
                    pass
                for resampled in resampler.resample(None):
                    if self._stop_decoder.is_set():
                        return
                    chunk = _frame_to_float32_array(resampled, ch)
                    if chunk.size > 0:
                        self._put_chunk(chunk)

                # Signal EOF sentinel
                while not self._stop_decoder.is_set():
                    try:
                        self._pcm_queue.put(None, timeout=0.1)
                        break
                    except queue.Full:
                        continue
        except Exception as exc:
            if not self._stop_decoder.is_set() and self._on_error:
                self._on_error(f"Decode error ({Path(path).name}): {exc}")
        finally:
            if slice_stream is not None:
                slice_stream.close()

    def _put_chunk(self, chunk: np.ndarray) -> None:
        while not self._stop_decoder.is_set():
            try:
                self._pcm_queue.put(chunk, timeout=0.05)
                return
            except queue.Full:
                continue

    def _audio_callback(self, outdata: np.ndarray, frames: int, _time_info, _status) -> None:
        if self._flush_requested:
            self._callback_chunk = None
            self._callback_offset = 0
            self._flush_requested = False

        with self._lock:
            state = self._state
            gain = 0.0 if self._muted else self._volume
            gen = self._generation

        if state != PlaybackState.PLAYING:
            outdata.fill(0.0)
            return

        filled = 0
        eof_reached = False

        while filled < frames:
            if self._callback_chunk is None:
                try:
                    nxt = self._pcm_queue.get_nowait()
                except queue.Empty:
                    break
                if nxt is None:
                    eof_reached = True
                    break
                self._callback_chunk = nxt
                self._callback_offset = 0

            avail = self._callback_chunk.shape[0] - self._callback_offset
            need = frames - filled
            take = min(avail, need)
            outdata[filled : filled + take] = self._callback_chunk[
                self._callback_offset : self._callback_offset + take
            ]
            filled += take
            self._callback_offset += take
            if self._callback_offset >= self._callback_chunk.shape[0]:
                self._callback_chunk = None
                self._callback_offset = 0

        if filled < frames:
            outdata[filled:].fill(0.0)

        if gain != 1.0 and filled > 0:
            outdata[:filled] *= gain

        if filled > 0:
            with self._lock:
                self._played_samples += filled

        if eof_reached:
            should_notify = False
            with self._lock:
                if self._eof_notified_gen != gen and self._state == PlaybackState.PLAYING:
                    self._eof_notified_gen = gen
                    self._state = PlaybackState.STOPPED
                    should_notify = True
            if should_notify and self._on_track_finished:
                threading.Thread(target=self._on_track_finished, daemon=True).start()
