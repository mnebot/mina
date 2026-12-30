import asyncio
import time
from types import SimpleNamespace

import pytest

from mina.voice_playback import AudioPlaybackError, JabraAudioPlayback


class PortAudioError(Exception):
    pass


class CallbackStop(Exception):
    pass


class Stream:
    def __init__(self, callback, *, channels, finished_callback=None, fail_start=False):
        self.callback = callback
        self.finished_callback = finished_callback
        self.channels = channels
        self.fail_start = fail_start
        self.aborted = False
        self.closed = False
        self.active = True
        self.draining = False

    def start(self):
        if self.fail_start:
            raise PortAudioError("private device details")

    def abort(self):
        self.aborted = True
        self.active = False

    def close(self):
        self.closed = True

    def render(self, frames, time_info=None):
        result = bytearray(frames * 2 * self.channels)
        try:
            self.callback(result, frames, time_info, False)
        except CallbackStop:
            self.draining = True
        return bytes(result)

    def complete(self):
        assert self.draining
        self.active = False
        if self.finished_callback is not None:
            self.finished_callback()


class SoundDevice:
    PortAudioError = PortAudioError
    CallbackStop = CallbackStop

    def __init__(self, *, output=True, channels=2, fail_start=False):
        self.output = output
        self.channels = channels
        self.fail_start = fail_start
        self.streams = []
        self.settings = []

    def query_hostapis(self):
        return [{"name": "ALSA"}, {"name": "PulseAudio"}]

    def query_devices(self):
        return [
            {"name": "Jabra SPEAK 510", "hostapi": 0, "max_output_channels": self.channels if self.output else 0},
            {"name": "Jabra SPEAK 510", "hostapi": 1, "max_output_channels": 1},
        ]

    def RawOutputStream(self, **kwargs):
        self.settings.append(kwargs)
        stream = Stream(
            kwargs["callback"], channels=kwargs["channels"],
            finished_callback=kwargs.get("finished_callback"), fail_start=self.fail_start,
        )
        self.streams.append(stream)
        return stream


def test_output_preserves_order_and_uses_announced_rate():
    async def run():
        device = SoundDevice()
        player = JabraAudioPlayback(sounddevice=device)
        await player.start("first", 22050)
        assert device.settings[0]["samplerate"] == 22050
        assert device.settings[0]["channels"] == 2
        await player.put("first", b"\1\0\2\0")
        await player.put("first", b"\3\0")
        stream = device.streams[0]
        assert stream.render(2) == b"\1\0\1\0\2\0\2\0"
        assert stream.render(2) == b"\3\0\3\0\0\0\0\0"
        player.finish("first")
        await player.stop()
        assert stream.aborted and stream.closed

    asyncio.run(run())


def test_mono_output_preserves_samples():
    async def run():
        device = SoundDevice(channels=1)
        player = JabraAudioPlayback(sounddevice=device)
        await player.start("first", 48000)
        await player.put("first", b"\x01\x80\xff\x7f")
        assert device.settings[0]["channels"] == 1
        assert device.streams[0].render(2) == b"\x01\x80\xff\x7f"
        await player.stop()

    asyncio.run(run())


def test_output_level_tracks_played_audio_and_silence():
    async def run():
        device = SoundDevice(channels=1)
        player = JabraAudioPlayback(sounddevice=device)
        levels = []
        await player.start("first", 16000, on_level=levels.append)
        await player.put("first", b"\x00\x40" * 2)
        stream = device.streams[0]
        stream.render(2)
        stream.render(2)
        assert levels == pytest.approx([0.5, 0.0])
        assert all(isinstance(level, float) for level in levels)
        await player.stop()

    asyncio.run(run())


def test_latency_is_reported_once_when_audio_reaches_output_callback():
    async def run():
        device = SoundDevice()
        player = JabraAudioPlayback(sounddevice=device)
        timestamps = []
        await player.start("first", 16000, timestamps.append)
        stream = device.streams[0]
        stream.render(1)
        await asyncio.sleep(0)
        assert timestamps == []
        await player.put("first", b"\1\0\2\0")
        before = time.monotonic()
        stream.render(1, SimpleNamespace(currentTime=3.0, outputBufferDacTime=3.25))
        await asyncio.sleep(0)
        assert len(timestamps) == 1
        assert timestamps[0] >= before + 0.25
        stream.render(1)
        await asyncio.sleep(0)
        assert len(timestamps) == 1
        await player.stop()

    asyncio.run(run())


def test_interrupt_clears_queued_audio_and_unblocks_backpressure():
    async def run():
        device = SoundDevice()
        player = JabraAudioPlayback(sounddevice=device)
        await player.start("first", 22050)
        stream = device.streams[0]
        for value in range(4):
            await player.put("first", bytes([value, 0]))
        blocked = asyncio.create_task(player.put("first", b"\5\0"))
        await asyncio.sleep(0.03)
        assert not blocked.done()
        await player.stop()
        await asyncio.wait_for(blocked, 1)
        assert stream.render(4) == b"\0" * 16
        await player.start("second", 16000)
        await player.put("first", b"\7\0")
        await player.put("second", b"\6\0")
        assert device.streams[1].render(1) == b"\6\0\6\0"
        await player.stop()

    asyncio.run(run())


def test_drain_waits_for_response_end_queued_audio_and_device_completion():
    async def run():
        device = SoundDevice(channels=1)
        player = JabraAudioPlayback(sounddevice=device)
        drained = []
        await player.start("first", 16000, on_drained=lambda: drained.append("first"))
        stream = device.streams[0]
        await player.put("first", b"\1\0\2\0")
        assert stream.render(1) == b"\1\0"
        assert not stream.draining
        player.finish("first")
        assert drained == []
        assert stream.render(1) == b"\2\0"
        assert stream.draining
        await asyncio.sleep(0)
        assert drained == []
        stream.complete()
        await asyncio.sleep(0)
        assert drained == ["first"]
        await player.stop()

    asyncio.run(run())


def test_cancelled_playback_does_not_notify_old_drain():
    async def run():
        device = SoundDevice(channels=1)
        player = JabraAudioPlayback(sounddevice=device)
        drained = []
        await player.start("first", 16000, on_drained=lambda: drained.append("first"))
        stream = device.streams[0]
        await player.put("first", b"\1\0")
        player.finish("first")
        stream.render(1)
        await player.stop()
        stream.complete()
        await asyncio.sleep(0)
        assert drained == []

    asyncio.run(run())


def test_streaming_pause_is_not_response_completion():
    async def run():
        device = SoundDevice(channels=1)
        player = JabraAudioPlayback(sounddevice=device)
        drained = []
        await player.start("first", 16000, on_drained=lambda: drained.append(True))
        stream = device.streams[0]
        await player.put("first", b"\1\0")
        stream.render(1)
        assert stream.render(1) == b"\0\0"
        assert not stream.draining
        await player.put("first", b"\2\0")
        assert stream.render(1) == b"\2\0"
        player.finish("first")
        stream.render(1)
        assert stream.draining
        stream.complete()
        await asyncio.sleep(0)
        assert drained == [True]
        await player.stop()

    asyncio.run(run())


def test_missing_device_and_unsupported_sample_rate_are_explicit():
    with pytest.raises(AudioPlaybackError, match="missing or ambiguous"):
        JabraAudioPlayback(sounddevice=SoundDevice(output=False))

    async def run():
        device = SoundDevice(fail_start=True)
        player = JabraAudioPlayback(sounddevice=device)
        with pytest.raises(AudioPlaybackError) as error:
            await player.start("first", 22050)
        assert "private" not in str(error.value)
        assert device.streams[0].closed

    asyncio.run(run())
