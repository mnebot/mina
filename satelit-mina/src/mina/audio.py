from dataclasses import dataclass
import logging
import math
from queue import Empty, Full, Queue
import struct
from threading import Event, Lock, Thread
from typing import Mapping, Protocol, Sequence


SAMPLE_RATE = 16000
SAMPLE_WIDTH = 2
CHANNELS = 1
WAKE_WORD_FRAME_SAMPLES = 1280
VAD_FRAME_SAMPLES = 320
UTTERANCE_SILENCE_THRESHOLD = 500
AUDIO_BUFFER_BLOCKS = 32


logger = logging.getLogger(__name__)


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

    def loss_count(self) -> int:
        """Return the number of input blocks lost since this stream opened."""

    def close(self) -> None:
        """Close the input stream."""


class AudioDeviceBackend(Protocol):
    def list_devices(self) -> Sequence[AudioDevice]:
        """Return audio devices visible to the host."""

    def open_input(self, identifier: str) -> AudioInputStream:
        """Open an input stream for the specified device."""


class VoiceActivityDetector(Protocol):
    def is_speech(self, audio: bytes) -> bool:
        """Return whether a 20 ms PCM frame contains speech."""


class WebRtcVoiceActivityDetector:
    def __init__(self) -> None:
        try:
            import _webrtcvad
            import webrtcvad
        except ImportError as error:
            raise AudioDeviceError(
                "Voice activity detection is unavailable; install the voice dependencies"
            ) from error
        self._vad = webrtcvad.Vad(2)
        self._error_type = _webrtcvad.Error

    def is_speech(self, audio: bytes) -> bool:
        try:
            return self._vad.is_speech(audio, SAMPLE_RATE)
        except self._error_type as error:
            raise AudioDeviceError("Voice activity detection failed") from error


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
        latency: str,
    ) -> _RawAudioStream: ...


class _SoundDeviceInputStream:
    def __init__(self, stream: _RawAudioStream, sounddevice: _SoundDeviceAPI) -> None:
        self._stream = stream
        self._sounddevice = sounddevice
        self._audio_blocks: Queue[bytes] = Queue(maxsize=AUDIO_BUFFER_BLOCKS)
        self._pending_audio = bytearray()
        self._stopping = Event()
        self._reader_error: Exception | None = None
        self._loss_lock = Lock()
        self._lost_blocks = 0
        try:
            self._stream.start()
        except sounddevice.PortAudioError as error:
            self._stream.close()
            raise OSError("Unable to start ALSA input stream") from error
        self._reader = Thread(
            target=self._read_continuously,
            name="mina-alsa-reader",
            daemon=True,
        )
        self._reader.start()

    def capture(self) -> bytes:
        return self.capture_frames(WAKE_WORD_FRAME_SAMPLES)

    def capture_frames(self, frame_count: int) -> bytes:
        if frame_count < 1:
            raise ValueError("frame_count must be positive")
        byte_count = frame_count * SAMPLE_WIDTH
        while len(self._pending_audio) < byte_count:
            try:
                self._pending_audio.extend(
                    self._audio_blocks.get(timeout=0.1)
                )
            except Empty:
                if self._reader_error is not None:
                    raise AudioDeviceError(
                        "Unable to capture audio from ALSA input"
                    ) from self._reader_error
                if self._stopping.is_set():
                    raise AudioDeviceError("ALSA input stream is closed")
        audio = bytes(self._pending_audio[:byte_count])
        del self._pending_audio[:byte_count]
        return audio

    def loss_count(self) -> int:
        with self._loss_lock:
            return self._lost_blocks

    def close(self) -> None:
        self._stopping.set()
        # Let the active PortAudio read finish before closing its stream.
        self._reader.join(timeout=1)
        try:
            self._stream.close()
        except self._sounddevice.PortAudioError as error:
            raise AudioDeviceError("Unable to close ALSA input stream") from error
        finally:
            self._reader.join(timeout=1)
        if self._reader.is_alive():
            raise AudioDeviceError("Unable to stop ALSA input reader")

    def _read_continuously(self) -> None:
        overflow_in_progress = False
        while not self._stopping.is_set():
            try:
                audio, overflowed = self._stream.read(WAKE_WORD_FRAME_SAMPLES)
            except self._sounddevice.PortAudioError as error:
                self._record_reader_error(error)
                return
            if overflowed and not overflow_in_progress:
                logger.warning(
                    "ALSA input stream overflowed; dropping stale audio when needed"
                )
            if overflowed:
                self._record_loss()
            overflow_in_progress = overflowed
            if not audio:
                continue
            self._queue_latest(audio)

    def _record_reader_error(self, error: Exception) -> None:
        if not self._stopping.is_set():
            self._reader_error = error

    def _queue_latest(self, audio: bytes) -> None:
        if not self._try_queue(audio):
            self._record_loss()
            self._discard_oldest()
            if not self._try_queue(audio):
                self._record_loss()

    def _record_loss(self) -> None:
        with self._loss_lock:
            self._lost_blocks += 1

    def _try_queue(self, audio: bytes) -> bool:
        try:
            self._audio_blocks.put_nowait(audio)
        except Full:
            return False
        return True

    def _discard_oldest(self) -> None:
        try:
            self._audio_blocks.get_nowait()
        except Empty:
            pass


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
                latency="high",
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
        vad: VoiceActivityDetector | None = None,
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
        self._vad = vad
        try:
            self._stream = backend.open_input(device.identifier)
        except OSError as error:
            raise AudioDeviceError(
                f"Unable to open audio input device {device.name!r}"
            ) from error

    def capture(self) -> bytes:
        return self._stream.capture()

    def loss_count(self) -> int:
        return self._stream.loss_count()

    def capture_utterance(
        self,
        *,
        silence_duration_seconds: int = 2,
        max_duration_seconds: int = 25,
        silence_threshold: int = UTTERANCE_SILENCE_THRESHOLD,
    ) -> bytes:
        self._validate_capture_settings(
            silence_duration_seconds, max_duration_seconds, silence_threshold
        )

        silence_frames_required = SAMPLE_RATE * silence_duration_seconds
        frames_remaining = SAMPLE_RATE * max_duration_seconds
        silent_frames = 0
        speech_detected = False
        utterance = bytearray()

        while frames_remaining:
            block_samples = VAD_FRAME_SAMPLES if self._vad else WAKE_WORD_FRAME_SAMPLES
            frame_count = min(block_samples, frames_remaining)
            audio = self._capture_frame(frame_count)
            frames_remaining -= frame_count

            speech_detected, silent_frames = self._append_frame(
                utterance,
                audio,
                frame_count,
                speech_detected,
                silent_frames,
                silence_threshold,
            )
            if speech_detected and silent_frames >= silence_frames_required:
                del utterance[-silent_frames * SAMPLE_WIDTH :]
                break

        return bytes(utterance)

    @staticmethod
    def _validate_capture_settings(
        silence_duration_seconds: int,
        max_duration_seconds: int,
        silence_threshold: int,
    ) -> None:
        if silence_duration_seconds < 1:
            raise ValueError("silence_duration_seconds must be positive")
        if max_duration_seconds < 1:
            raise ValueError("max_duration_seconds must be positive")
        if silence_threshold < 0:
            raise ValueError("silence_threshold must not be negative")

    def _capture_frame(self, frame_count: int) -> bytes:
        audio = self._stream.capture_frames(frame_count)
        if len(audio) != frame_count * SAMPLE_WIDTH:
            raise AudioDeviceError(
                "ALSA input returned an incomplete PCM audio block"
            )
        return audio

    def _append_frame(
        self,
        utterance: bytearray,
        audio: bytes,
        frame_count: int,
        speech_detected: bool,
        silent_frames: int,
        silence_threshold: int,
    ) -> tuple[bool, int]:
        is_speech = (
            self._vad.is_speech(audio)
            if self._vad
            else not self._is_silent(audio, silence_threshold)
        )
        if is_speech:
            utterance.extend(audio)
            return True, 0
        if not speech_detected:
            return False, 0
        utterance.extend(audio)
        return True, silent_frames + frame_count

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
