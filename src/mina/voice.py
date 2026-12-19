import logging
from pathlib import Path
from queue import Full, Queue
from threading import Lock, Thread
from typing import Callable, Optional, Protocol

from mina.core import Core
from mina.output import TeeTextOutput
from mina.ports import TextInputPort, TextOutputPort


class AudioCapturePort(Protocol):
    def capture(self) -> bytes:
        """Capture one audio segment for wake-word evaluation."""


class PostWakeAudioCapturePort(AudioCapturePort, Protocol):
    def capture_utterance(
        self,
        *,
        silence_duration_seconds: int = 2,
        max_duration_seconds: int = 25,
        silence_threshold: int = 500,
    ) -> bytes:
        """Capture a fresh utterance after wake-word detection."""

    def close(self) -> None:
        """Close the audio input."""


class WakeWordPort(Protocol):
    def is_detected(self, audio: bytes) -> bool:
        """Return whether the audio segment contains the configured wake word."""


class WakeWordTriggeredAudioInput:
    def __init__(
        self,
        audio: PostWakeAudioCapturePort,
        wake_word: WakeWordPort,
        *,
        silence_duration_seconds: int = 2,
    ) -> None:
        self._audio = audio
        self._wake_word = wake_word
        self._silence_duration_seconds = silence_duration_seconds

    def capture_utterance(self) -> Optional[bytes]:
        wake_word_audio = self._audio.capture()
        if not self._wake_word.is_detected(wake_word_audio):
            return None
        utterance = self._audio.capture_utterance(
            silence_duration_seconds=self._silence_duration_seconds
        )
        return utterance or None


class SpeechRecognitionPort(Protocol):
    def transcribe(self, audio: bytes, *, language: str) -> str:
        """Transcribe an audio segment using the requested language."""


class SpeechSynthesisPort(Protocol):
    def synthesize(self, text: str, *, language: str) -> bytes:
        """Synthesize text into audio using the requested language."""


class AudioPlaybackPort(Protocol):
    def play(self, audio: bytes) -> None:
        """Play synthesized audio through the configured output device."""


class VoiceAdapterError(RuntimeError):
    """Raised when a speech or playback adapter cannot process a response."""


class VoiceOutputQueueFull(VoiceAdapterError):
    """Raised when the bounded spoken-response queue has no free capacity."""


class VoiceInputPipeline:
    def __init__(
        self,
        audio: AudioCapturePort,
        wake_word: WakeWordPort,
        speech_recognition: SpeechRecognitionPort,
        text_input: TextInputPort,
    ) -> None:
        self._audio = audio
        self._wake_word = wake_word
        self._speech_recognition = speech_recognition
        self._text_input = text_input

    def process_once(self) -> bool:
        audio = self._audio.capture()
        if not self._wake_word.is_detected(audio):
            return False

        request = self._speech_recognition.transcribe(audio, language="ca")
        self._text_input.submit(request)
        return True


class QueuedSpeechOutput(TextOutputPort):
    def __init__(
        self,
        speech_synthesis: SpeechSynthesisPort,
        audio_playback: AudioPlaybackPort,
        *,
        queue_capacity: int = 4,
        error_handler: Optional[Callable[[VoiceAdapterError], None]] = None,
    ) -> None:
        if queue_capacity < 1:
            raise ValueError("queue_capacity must be positive")

        self._speech_synthesis = speech_synthesis
        self._audio_playback = audio_playback
        self._queue: Queue[Optional[str]] = Queue(maxsize=queue_capacity)
        self._error_handler = error_handler or self._log_error
        self._lock = Lock()
        self._closed = False
        self._worker = Thread(
            target=self._run,
            name="mina-voice-output",
            daemon=True,
        )
        self._worker.start()

    def send(self, response: str) -> None:
        with self._lock:
            if self._closed:
                raise VoiceAdapterError("Voice output is closed")
            try:
                self._queue.put_nowait(response)
            except Full as error:
                raise VoiceOutputQueueFull(
                    "Spoken-response queue is full"
                ) from error

    def close(self, timeout: Optional[float] = None) -> None:
        with self._lock:
            if not self._closed:
                self._closed = True
                self._queue.put(None)
        self._worker.join(timeout)
        if self._worker.is_alive():
            raise TimeoutError("Voice output worker did not stop in time")

    def _run(self) -> None:
        while True:
            response = self._queue.get()
            try:
                if response is None:
                    return

                try:
                    audio = self._speech_synthesis.synthesize(
                        response,
                        language="ca",
                    )
                    self._audio_playback.play(audio)
                except VoiceAdapterError as error:
                    self._error_handler(error)
            finally:
                self._queue.task_done()

    @staticmethod
    def _log_error(error: VoiceAdapterError) -> None:
        logging.getLogger(__name__).error(
            "Voice response processing failed: %s",
            error,
        )


class VoiceRuntime:
    def __init__(
        self,
        audio: AudioCapturePort,
        wake_word: WakeWordPort,
        speech_recognition: SpeechRecognitionPort,
        speech_synthesis: SpeechSynthesisPort,
        audio_playback: AudioPlaybackPort,
        *,
        output_log_path: Optional[Path] = None,
        queue_capacity: int = 4,
        error_handler: Optional[Callable[[VoiceAdapterError], None]] = None,
    ) -> None:
        self._output = QueuedSpeechOutput(
            speech_synthesis,
            audio_playback,
            queue_capacity=queue_capacity,
            error_handler=error_handler,
        )
        self._input = VoiceInputPipeline(
            audio,
            wake_word,
            speech_recognition,
            Core(TeeTextOutput(self._output, log_path=output_log_path)),
        )

    def process_once(self) -> bool:
        return self._input.process_once()

    def close(self, timeout: Optional[float] = None) -> None:
        self._output.close(timeout)
