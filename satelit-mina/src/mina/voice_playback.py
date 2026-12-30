"""Bounded interruptible PCM playback on the configured ALSA device."""

import asyncio
from collections import deque
from collections.abc import Callable, Mapping, Sequence
import logging
from threading import Lock
import time
from typing import Protocol

from mina.voice_display_level import pcm_level


_LOG = logging.getLogger(__name__)
_QUEUE_CAPACITY = 4


class AudioPlaybackError(RuntimeError):
    pass


class _OutputBuffer(Protocol):
    def __setitem__(self, index: slice, value: bytearray) -> None: ...


class _OutputStream(Protocol):
    @property
    def active(self) -> bool: ...

    def start(self) -> None: ...

    def abort(self) -> None: ...

    def close(self) -> None: ...


class _SoundDevice(Protocol):
    PortAudioError: type[Exception]
    CallbackStop: type[Exception]

    def query_hostapis(self) -> Sequence[Mapping[str, object]]: ...

    def query_devices(self) -> Sequence[Mapping[str, object]]: ...

    def RawOutputStream(
        self, *, device: int, samplerate: int, channels: int, dtype: str,
        callback: Callable[[_OutputBuffer, int, object, object], None],
        finished_callback: Callable[[], None],
    ) -> _OutputStream: ...


class JabraAudioPlayback:
    def __init__(
        self, *, device_name: str = "Jabra SPEAK 510", sounddevice: _SoundDevice | None = None
    ) -> None:
        if not device_name.strip():
            raise ValueError("An output audio device name is required")
        if sounddevice is None:
            try:
                import sounddevice as sounddevice_module
            except ImportError:
                raise AudioPlaybackError("Audio playback dependency is unavailable") from None
            sounddevice = sounddevice_module
        self._sounddevice = sounddevice
        try:
            hosts = sounddevice.query_hostapis()
            devices = sounddevice.query_devices()
        except sounddevice.PortAudioError:
            raise AudioPlaybackError("Cannot enumerate ALSA output devices") from None
        alsa = {index for index, host in enumerate(hosts) if str(host.get("name", "")).casefold() == "alsa"}
        matches = [
            index for index, device in enumerate(devices)
            if device.get("hostapi") in alsa
            and device_name.casefold() in str(device.get("name", "")).casefold()
            and int(device.get("max_output_channels", 0)) > 0
        ]
        if len(matches) != 1:
            raise AudioPlaybackError("Configured ALSA output device is missing or ambiguous")
        self._device = matches[0]
        self._channels = min(2, int(devices[self._device]["max_output_channels"]))
        self._guard = Lock()
        self._operation = asyncio.Lock()
        self._current: str | None = None
        self._queue: deque[bytes] = deque()
        self._pending = b""
        self._stream: _OutputStream | None = None
        self._underflow = False
        self._first_audio: Callable[[float], None] | None = None
        self._on_drained: Callable[[], None] | None = None
        self._on_level: Callable[[float], None] | None = None
        self._finishing = False
        self._draining = False
        self._loop: asyncio.AbstractEventLoop | None = None

    def _take_audio(self, data: bytearray, size: int) -> None:
        while len(data) < size and self._current is not None:
            if not self._pending:
                if not self._queue:
                    break
                self._pending = self._queue.popleft()
            length = min(size - len(data), len(self._pending))
            data.extend(self._pending[:length])
            self._pending = self._pending[length:]

    def _callback(self, output: _OutputBuffer, frames: int, time_info: object, status: object) -> None:
        size = frames * 2 * self._channels
        data = bytearray()
        first_audio = None
        loop = None
        stop_after_buffer = False
        on_level = None
        with self._guard:
            if status:
                self._underflow = True
            self._take_audio(data, size)
            if data and self._first_audio is not None:
                first_audio, self._first_audio = self._first_audio, None
                loop = self._loop
            if self._finishing and not self._pending and not self._queue:
                self._draining = True
                stop_after_buffer = True
            on_level = self._on_level
        if first_audio is not None and loop is not None:
            played_at = time.monotonic()
            dac_time = getattr(time_info, "outputBufferDacTime", None)
            current_time = getattr(time_info, "currentTime", None)
            if isinstance(dac_time, (int, float)) and isinstance(current_time, (int, float)):
                played_at += max(0.0, dac_time - current_time)
            loop.call_soon_threadsafe(first_audio, played_at)
        data.extend(b"\0" * (size - len(data)))
        output[:] = data
        if on_level is not None:
            on_level(pcm_level(data))
        if stop_after_buffer:
            raise self._sounddevice.CallbackStop

    def _stream_finished(self, interaction_id: str) -> None:
        with self._guard:
            if self._current != interaction_id or not self._draining:
                return
            callback, self._on_drained = self._on_drained, None
            loop = self._loop
        if callback is not None and loop is not None:
            loop.call_soon_threadsafe(self._notify_drained, interaction_id, callback)

    def _notify_drained(self, interaction_id: str, callback: Callable[[], None]) -> None:
        with self._guard:
            if self._current != interaction_id or not self._draining:
                return
        callback()

    def _report_underflow(self) -> None:
        with self._guard:
            underflow = self._underflow
            self._underflow = False
        if underflow:
            _LOG.warning("ALSA output reported an audio playback underrun")

    def _open(self, interaction_id: str, sample_rate: int) -> _OutputStream:
        stream = None
        try:
            stream = self._sounddevice.RawOutputStream(
                device=self._device, samplerate=sample_rate, channels=self._channels, dtype="int16",
                callback=self._callback,
                finished_callback=lambda: self._stream_finished(interaction_id),
            )
            stream.start()
            return stream
        except self._sounddevice.PortAudioError:
            if stream is not None:
                try:
                    stream.close()
                except self._sounddevice.PortAudioError:
                    raise AudioPlaybackError("Cannot close ALSA output after startup failure") from None
            raise AudioPlaybackError("Cannot start ALSA output at the received sample rate") from None

    def _close(self, stream: _OutputStream) -> None:
        try:
            try:
                if stream.active:
                    stream.abort()
            finally:
                stream.close()
        except self._sounddevice.PortAudioError:
            raise AudioPlaybackError("Cannot stop ALSA output") from None

    async def _stop_locked(self) -> None:
        with self._guard:
            self._current = None
            self._queue.clear()
            self._pending = b""
            self._first_audio = None
            self._on_drained = None
            self._on_level = None
            self._finishing = False
            self._draining = False
            self._loop = None
            stream = self._stream
            self._stream = None
        self._report_underflow()
        if stream is not None:
            task = asyncio.create_task(asyncio.to_thread(self._close, stream))
            try:
                await asyncio.shield(task)
            except asyncio.CancelledError:
                await task
                raise

    async def start(
        self, interaction_id: str, sample_rate: int,
        on_first_audio: Callable[[float], None] | None = None,
        on_drained: Callable[[], None] | None = None,
        on_level: Callable[[float], None] | None = None,
    ) -> None:
        if isinstance(sample_rate, bool) or not 8000 <= sample_rate <= 96000:
            raise AudioPlaybackError("Invalid output sample rate")
        async with self._operation:
            await self._stop_locked()
            with self._guard:
                self._current = interaction_id
                self._first_audio = on_first_audio
                self._on_drained = on_drained
                self._on_level = on_level
                self._loop = asyncio.get_running_loop()
            task = asyncio.create_task(asyncio.to_thread(self._open, interaction_id, sample_rate))
            try:
                self._stream = await asyncio.shield(task)
            except asyncio.CancelledError:
                try:
                    stream = await task
                    await asyncio.to_thread(self._close, stream)
                finally:
                    with self._guard:
                        self._current = None
                        self._first_audio = None
                        self._on_drained = None
                        self._on_level = None
                        self._loop = None
                raise
            except AudioPlaybackError:
                with self._guard:
                    self._current = None
                    self._first_audio = None
                    self._on_drained = None
                    self._on_level = None
                    self._loop = None
                raise

    async def put(self, interaction_id: str, pcm: bytes) -> None:
        if not pcm or len(pcm) > 32000 or len(pcm) % 2:
            raise AudioPlaybackError("Invalid output PCM")
        if self._channels == 2:
            stereo = bytearray(len(pcm) * 2)
            stereo[0::4] = stereo[2::4] = pcm[0::2]
            stereo[1::4] = stereo[3::4] = pcm[1::2]
            pcm = bytes(stereo)
        while True:
            with self._guard:
                if interaction_id != self._current:
                    return
                if len(self._queue) < _QUEUE_CAPACITY:
                    self._queue.append(pcm)
                    break
            await asyncio.sleep(0.01)
        self._report_underflow()

    def finish(self, interaction_id: str) -> None:
        with self._guard:
            if interaction_id != self._current:
                return
            if self._on_drained is not None:
                self._finishing = True
        self._report_underflow()

    async def stop(self) -> None:
        async with self._operation:
            await self._stop_locked()
