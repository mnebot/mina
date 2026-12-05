from typing import Optional, Sequence

import pytest

from mina.audio import AudioDevice, AudioDeviceError, JabraAudioCapture


class FakeStream:
    def capture(self) -> bytes:
        return b"jabra-audio"


class FakeBackend:
    def __init__(
        self,
        devices: Sequence[AudioDevice],
        *,
        open_error: Optional[OSError] = None,
    ) -> None:
        self.devices = devices
        self.open_error = open_error
        self.opened_identifier: Optional[str] = None

    def list_devices(self) -> Sequence[AudioDevice]:
        return self.devices

    def open_input(self, identifier: str) -> FakeStream:
        self.opened_identifier = identifier
        if self.open_error is not None:
            raise self.open_error
        return FakeStream()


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
