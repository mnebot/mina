from threading import Event, Thread
from typing import Optional, Sequence

import pytest

from mina.audio import (
    AlsaAudioDeviceBackend,
    AudioDevice,
    AudioDeviceError,
    JabraAudioCapture,
    _SoundDeviceInputStream,
)


class FakeStream:
    def __init__(
        self,
        *,
        chunks: Optional[list[bytes]] = None,
        sample_value: int = 1000,
    ) -> None:
        self.requested_frames: list[int] = []
        self.closed = False
        self.chunks = chunks or []
        self.sample_value = sample_value

    def capture(self) -> bytes:
        return b"jabra-audio"

    def capture_frames(self, frame_count: int) -> bytes:
        self.requested_frames.append(frame_count)
        if self.chunks:
            return self.chunks.pop(0)
        sample = self.sample_value.to_bytes(2, "little", signed=True)
        return sample * frame_count

    def close(self) -> None:
        self.closed = True


def pcm_chunk(frame_count: int, sample_value: int) -> bytes:
    sample = sample_value.to_bytes(2, "little", signed=True)
    return sample * frame_count


class FakeBackend:
    def __init__(
        self,
        devices: Sequence[AudioDevice],
        *,
        open_error: Optional[OSError] = None,
        stream: Optional[FakeStream] = None,
    ) -> None:
        self.devices = devices
        self.open_error = open_error
        self.opened_identifier: Optional[str] = None
        self.stream = stream or FakeStream()

    def list_devices(self) -> Sequence[AudioDevice]:
        return self.devices

    def open_input(self, identifier: str) -> FakeStream:
        self.opened_identifier = identifier
        if self.open_error is not None:
            raise self.open_error
        return self.stream


class FakePortAudioError(Exception):
    pass


class FakeRawInputStream:
    def __init__(
        self,
        *,
        fail_start: bool = False,
        fail_close: bool = False,
    ) -> None:
        self.fail_start = fail_start
        self.fail_close = fail_close
        self.closed = False

    def start(self) -> None:
        if self.fail_start:
            raise FakePortAudioError("device unavailable")

    def read(self, frames: int) -> tuple[bytes, bool]:
        assert frames == 1280
        return pcm_chunk(frames, 1000), False

    def close(self) -> None:
        if self.fail_close:
            raise FakePortAudioError("device close failed")
        self.closed = True


class OverflowRawInputStream(FakeRawInputStream):
    def __init__(self) -> None:
        super().__init__()
        self.read_count = 0

    def read(self, frames: int) -> tuple[bytes, bool]:
        self.read_count += 1
        return pcm_chunk(frames, 1000), self.read_count == 1


class FakeSoundDevice:
    PortAudioError = FakePortAudioError

    def __init__(
        self,
        *,
        fail_open: bool = False,
        fail_close: bool = False,
    ) -> None:
        self.fail_open = fail_open
        self.fail_close = fail_close
        self.opened_device: Optional[int] = None
        self.opened_configuration: Optional[dict[str, object]] = None

    def query_devices(self) -> Sequence[dict[str, object]]:
        return [
            {"name": "Jabra SPEAK 510", "hostapi": 0, "max_input_channels": 1},
            {"name": "Jabra SPEAK 510", "hostapi": 1, "max_input_channels": 1},
            {"name": "Speaker", "hostapi": 0, "max_input_channels": 0},
        ]

    def query_hostapis(self) -> Sequence[dict[str, object]]:
        return [{"name": "ALSA"}, {"name": "PulseAudio"}]

    def RawInputStream(
        self,
        *,
        device: int,
        samplerate: int,
        channels: int,
        dtype: str,
        blocksize: int,
        latency: str,
    ) -> FakeRawInputStream:
        self.opened_device = device
        self.opened_configuration = {
            "samplerate": samplerate,
            "channels": channels,
            "dtype": dtype,
            "blocksize": blocksize,
            "latency": latency,
        }
        if self.fail_open:
            raise FakePortAudioError("device unavailable")
        return FakeRawInputStream(fail_close=self.fail_close)


class OverflowSoundDevice(FakeSoundDevice):
    def RawInputStream(
        self,
        *,
        device: int,
        samplerate: int,
        channels: int,
        dtype: str,
        blocksize: int,
        latency: str,
    ) -> OverflowRawInputStream:
        del device, samplerate, channels, dtype, blocksize, latency
        return OverflowRawInputStream()


def test_alsa_backend_selects_only_alsa_inputs_and_captures() -> None:
    sounddevice = FakeSoundDevice()
    capture = JabraAudioCapture(AlsaAudioDeviceBackend(sounddevice))

    assert sounddevice.opened_device == 0
    assert sounddevice.opened_configuration == {
        "samplerate": 16000,
        "channels": 1,
        "dtype": "int16",
        "blocksize": 1280,
        "latency": "high",
    }
    assert capture.capture() == pcm_chunk(1280, 1000)
    capture.close()


def test_alsa_backend_recovers_from_input_overflow(
    caplog: pytest.LogCaptureFixture,
) -> None:
    capture = JabraAudioCapture(AlsaAudioDeviceBackend(OverflowSoundDevice()))

    assert capture.capture() == pcm_chunk(1280, 1000)
    assert "ALSA input stream overflowed" in caplog.text
    capture.close()


def test_alsa_backend_reports_missing_device_without_fallback() -> None:
    sounddevice = FakeSoundDevice()

    with pytest.raises(AudioDeviceError, match="No input audio device"):
        JabraAudioCapture(
            AlsaAudioDeviceBackend(sounddevice),
            device_name="Unconfigured microphone",
        )

    assert sounddevice.opened_device is None


def test_alsa_backend_reports_open_failure() -> None:
    backend = AlsaAudioDeviceBackend(FakeSoundDevice(fail_open=True))

    with pytest.raises(AudioDeviceError, match="Unable to open audio input device"):
        JabraAudioCapture(backend)


def test_alsa_backend_reports_close_failure() -> None:
    capture = JabraAudioCapture(
        AlsaAudioDeviceBackend(FakeSoundDevice(fail_close=True))
    )

    with pytest.raises(AudioDeviceError, match="Unable to close ALSA input stream"):
        capture.close()


def test_input_close_waits_for_inflight_read() -> None:
    class BlockingStream(FakeRawInputStream):
        def __init__(self) -> None:
            super().__init__()
            self.reading = Event()
            self.release = Event()
            self.closed_event = Event()

        def read(self, frames: int) -> tuple[bytes, bool]:
            self.reading.set()
            if not self.release.wait(timeout=3):
                raise FakePortAudioError("read timed out")
            return pcm_chunk(frames, 1000), False

        def close(self) -> None:
            self.closed_event.set()
            super().close()

    raw = BlockingStream()
    stream = _SoundDeviceInputStream(raw, FakeSoundDevice())
    assert raw.reading.wait(timeout=1)
    thread = Thread(target=stream.close)
    thread.start()
    try:
        assert not raw.closed_event.wait(timeout=0.1)
    finally:
        raw.release.set()
        thread.join(timeout=2)
    assert not thread.is_alive()
    assert raw.closed


def test_input_close_unblocks_a_stalled_read() -> None:
    class StalledStream(FakeRawInputStream):
        def __init__(self) -> None:
            super().__init__()
            self.reading = Event()
            self.release = Event()

        def read(self, frames: int) -> tuple[bytes, bool]:
            self.reading.set()
            if not self.release.wait(timeout=3):
                raise FakePortAudioError("read timed out")
            return pcm_chunk(frames, 1000), False

        def close(self) -> None:
            super().close()
            self.release.set()

    raw = StalledStream()
    stream = _SoundDeviceInputStream(raw, FakeSoundDevice())
    assert raw.reading.wait(timeout=1)
    stream.close()
    assert raw.closed
    assert not stream._reader.is_alive()


def test_jabra_audio_capture_opens_matching_input_device() -> None:
    backend = FakeBackend(
        [
            AudioDevice("default", "Default microphone", has_input=True),
            AudioDevice("jabra-1", "Jabra SPEAK 510 USB", has_input=True),
        ]
    )

    capture = JabraAudioCapture(backend)

    assert backend.opened_identifier == "jabra-1"
    assert capture.capture() == b"jabra-audio"


def test_jabra_audio_capture_reads_a_separate_post_wake_utterance() -> None:
    backend = FakeBackend(
        [AudioDevice("jabra-1", "Jabra SPEAK 510 USB", has_input=True)],
        stream=FakeStream(sample_value=1000),
    )
    capture = JabraAudioCapture(backend)

    utterance = capture.capture_utterance(max_duration_seconds=3)
    assert len(utterance) == 16000 * 3 * 2
    assert backend.opened_identifier == "jabra-1"
    assert sum(backend.stream.requested_frames) == 48000
    assert backend.stream.requested_frames[-1] == 640


def test_jabra_audio_capture_stops_after_two_seconds_of_silence() -> None:
    speech = pcm_chunk(1280, 1000)
    silence = pcm_chunk(1280, 0)
    stream = FakeStream(chunks=[speech] + [silence] * 25)
    backend = FakeBackend(
        [AudioDevice("jabra-1", "Jabra SPEAK 510 USB", has_input=True)],
        stream=stream,
    )
    capture = JabraAudioCapture(backend)

    assert capture.capture_utterance() == speech
    assert len(stream.requested_frames) == 26


def test_vad_capture_keeps_short_pauses_and_trims_three_seconds_of_silence() -> None:
    speech = pcm_chunk(320, 1000)
    silence = pcm_chunk(320, 0)
    stream = FakeStream(
        chunks=[silence, speech] + [silence] * 100 + [speech] + [silence] * 150,
        sample_value=0,
    )
    backend = FakeBackend(
        [AudioDevice("jabra-1", "Jabra SPEAK 510 USB", has_input=True)],
        stream=stream,
    )

    class FakeVad:
        def is_speech(self, audio: bytes) -> bool:
            return audio == speech

    capture = JabraAudioCapture(backend, vad=FakeVad())

    assert capture.capture_utterance(silence_duration_seconds=3) == (
        speech + silence * 100 + speech
    )
    assert len(stream.requested_frames) == 253
    assert set(stream.requested_frames) == {320}


def test_jabra_audio_capture_returns_empty_when_no_speech_follows_wake_word() -> None:
    stream = FakeStream(sample_value=0)
    backend = FakeBackend(
        [AudioDevice("jabra-1", "Jabra SPEAK 510 USB", has_input=True)],
        stream=stream,
    )
    capture = JabraAudioCapture(backend)

    assert capture.capture_utterance() == b""
    assert sum(stream.requested_frames) == 16000 * 25


def test_jabra_audio_capture_fails_without_falling_back() -> None:
    backend = FakeBackend(
        [AudioDevice("default", "Default microphone", has_input=True)]
    )

    with pytest.raises(AudioDeviceError, match="No input audio device"):
        JabraAudioCapture(backend)

    assert backend.opened_identifier is None


def test_jabra_audio_capture_rejects_ambiguous_matches() -> None:
    backend = FakeBackend(
        [
            AudioDevice("jabra-1", "Jabra SPEAK 510 USB", has_input=True),
            AudioDevice("jabra-2", "Jabra SPEAK 510 USB (2)", has_input=True),
        ]
    )

    with pytest.raises(AudioDeviceError, match="Multiple input audio devices"):
        JabraAudioCapture(backend)

    assert backend.opened_identifier is None


def test_jabra_audio_capture_reports_open_failure() -> None:
    backend = FakeBackend(
        [AudioDevice("jabra-1", "Jabra SPEAK 510 USB", has_input=True)],
        open_error=OSError("device is busy"),
    )

    with pytest.raises(AudioDeviceError, match="Unable to open audio input device"):
        JabraAudioCapture(backend)
