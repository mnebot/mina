from dataclasses import dataclass
import math
import struct
from typing import Mapping, Protocol, Sequence


SAMPLE_RATE = 16000
SAMPLE_WIDTH = 2
CHANNELS = 1
WAKE_WORD_FRAME_SAMPLES = 1280
UTTERANCE_SILENCE_THRESHOLD = 500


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

    def capture_frames(self, frame_count: int) -> bytes:
        """Capture a requested number of frames from an open input device."""

    def close(self) -> None:
        """Close the input stream."""


class AudioDeviceBackend(Protocol):
    def list_devices(self) -> Sequence[AudioDevice]:
        """Return audio devices visible to the host."""

    def open_input(self, identifier: str) -> AudioInputStream:
        """Open an input stream for the specified device."""


class _RawAudioStream(Protocol):
    def start(self) -> None: ...

    def read(self, frames: int) -> tuple[bytes, bool]: ...

    def close(self) -> None: ...


class _SoundDeviceAPI(Protocol):
    PortAudioError: type[Exception]

    def query_devices(self) -> Sequence[Mapping[str, object]]: ...

    def query_hostapis(self) -> Sequence[Mapping[str, object]]: ...

    def RawInputStream(
        self,
        *,
        device: int,
        samplerate: int,
        channels: int,
        dtype: str,
        blocksize: int,
    ) -> _RawAudioStream: ...


class _SoundDeviceInputStream:
    def __init__(self, stream: _RawAudioStream, sounddevice: _SoundDeviceAPI) -> None:
        self._stream = stream
        self._sounddevice = sounddevice
        try:
            self._stream.start()
        except sounddevice.PortAudioError as error:
            self._stream.close()
            raise OSError("Unable to start ALSA input stream") from error

    def capture(self) -> bytes:
        return self.capture_frames(WAKE_WORD_FRAME_SAMPLES)

    def capture_frames(self, frame_count: int) -> bytes:
        if frame_count < 1:
            raise ValueError("frame_count must be positive")
        try:
            audio, overflowed = self._stream.read(frame_count)
        except self._sounddevice.PortAudioError as error:
            raise AudioDeviceError("Unable to capture audio from ALSA input") from error
        if overflowed:
            raise AudioDeviceError("ALSA input stream overflowed")
        return audio

    def close(self) -> None:
        try:
            self._stream.close()
        except self._sounddevice.PortAudioError as error:
            raise AudioDeviceError("Unable to close ALSA input stream") from error


class AlsaAudioDeviceBackend:
    def __init__(self, sounddevice: _SoundDeviceAPI | None = None) -> None:
        if sounddevice is None:
            try:
                import sounddevice as sounddevice_module
            except ImportError as error:
                raise AudioDeviceError(
                    "Voice dependencies are missing; install mina-voice-assistant[voice]"
                ) from error
            sounddevice = sounddevice_module
        self._sounddevice = sounddevice

    def list_devices(self) -> Sequence[AudioDevice]:
        try:
            host_apis = self._sounddevice.query_hostapis()
            devices = self._sounddevice.query_devices()
        except self._sounddevice.PortAudioError as error:
            raise AudioDeviceError("Unable to enumerate ALSA audio devices") from error

        alsa_host_api_ids = {
            host_api_id
            for host_api_id, host_api in enumerate(host_apis)
            if str(host_api.get("name", "")).casefold() == "alsa"
        }
        return [
            AudioDevice(
                identifier=str(device_id),
                name=str(device.get("name", "")),
                has_input=int(device.get("max_input_channels", 0)) > 0,
            )
            for device_id, device in enumerate(devices)
            if device.get("hostapi") in alsa_host_api_ids
        ]

    def open_input(self, identifier: str) -> AudioInputStream:
        try:
            device_id = int(identifier)
        except ValueError as error:
            raise OSError(f"Invalid ALSA device identifier: {identifier!r}") from error

        try:
            stream = self._sounddevice.RawInputStream(
                device=device_id,
                samplerate=SAMPLE_RATE,
                channels=CHANNELS,
                dtype="int16",
                blocksize=WAKE_WORD_FRAME_SAMPLES,
            )
        except self._sounddevice.PortAudioError as error:
            raise OSError("Unable to open ALSA input device") from error
        return _SoundDeviceInputStream(stream, self._sounddevice)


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

    def capture_utterance(
        self,
        *,
        silence_duration_seconds: int = 2,
        max_duration_seconds: int = 25,
        silence_threshold: int = UTTERANCE_SILENCE_THRESHOLD,
    ) -> bytes:
        if silence_duration_seconds < 1:
            raise ValueError("silence_duration_seconds must be positive")
        if max_duration_seconds < 1:
            raise ValueError("max_duration_seconds must be positive")
        if silence_threshold < 0:
            raise ValueError("silence_threshold must not be negative")

        silence_frames_required = SAMPLE_RATE * silence_duration_seconds
        frames_remaining = SAMPLE_RATE * max_duration_seconds
        silent_frames = 0
        speech_detected = False
        utterance = bytearray()

        while frames_remaining:
            frame_count = min(WAKE_WORD_FRAME_SAMPLES, frames_remaining)
            audio = self._stream.capture_frames(frame_count)
            if len(audio) != frame_count * SAMPLE_WIDTH:
                raise AudioDeviceError(
                    "ALSA input returned an incomplete PCM audio block"
                )
            frames_remaining -= frame_count

            if self._is_silent(audio, silence_threshold):
                if speech_detected:
                    silent_frames += frame_count
                    utterance.extend(audio)
                    if silent_frames >= silence_frames_required:
                        del utterance[-silent_frames * SAMPLE_WIDTH :]
                        break
            else:
                speech_detected = True
                silent_frames = 0
                utterance.extend(audio)

        return bytes(utterance)

    def close(self) -> None:
        self._stream.close()

    @staticmethod
    def _is_silent(audio: bytes, threshold: int) -> bool:
        sample_count = len(audio) // SAMPLE_WIDTH
        if sample_count == 0:
            return True
        sum_of_squares = sum(
            sample[0] * sample[0]
            for sample in struct.iter_unpack("=h", audio)
        )
        return math.sqrt(sum_of_squares / sample_count) <= threshold
