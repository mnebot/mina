from dataclasses import dataclass
from typing import Protocol, Sequence


class AudioDeviceError(RuntimeError):
    """Raised when the configured audio input device cannot be used."""


@dataclass(frozen=True)
class AudioDevice:
    identifier: str
    name: str
    has_input: bool


class AudioInputStream(Protocol):
    def capture(self) -> bytes:
        """Capture one audio segment from an open input device."""


class AudioDeviceBackend(Protocol):
    def list_devices(self) -> Sequence[AudioDevice]:
        """Return audio devices visible to the host."""

    def open_input(self, identifier: str) -> AudioInputStream:
        """Open an input stream for the specified device."""


class JabraAudioCapture:
    def __init__(
        self,
        backend: AudioDeviceBackend,
        *,
        device_name: str = "Jabra SPEAK 510",
    ) -> None:
        if not device_name.strip():
            raise ValueError("device_name must not be empty")

        matches = [
            device
            for device in backend.list_devices()
            if device.has_input and device_name.casefold() in device.name.casefold()
        ]
        if not matches:
            raise AudioDeviceError(
                f"No input audio device matching {device_name!r} was detected"
            )
        if len(matches) > 1:
            raise AudioDeviceError(
                f"Multiple input audio devices match {device_name!r}; "
                "configure a more specific device name"
            )

        device = matches[0]
        try:
            self._stream = backend.open_input(device.identifier)
        except OSError as error:
            raise AudioDeviceError(
                f"Unable to open audio input device {device.name!r}"
            ) from error

    def capture(self) -> bytes:
        return self._stream.capture()
