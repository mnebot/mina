from pathlib import Path

from mina.cli import send_text
from mina.ports import TextInputPort
from mina.service import DEFAULT_SOCKET_PATH
from mina.voice import (
    PostWakeAudioCapturePort,
    SpeechRecognitionPort,
    VoiceAdapterError,
    WakeWordPort,
    WakeWordTriggeredAudioInput,
)


class MinaServiceTextInput(TextInputPort):
    def __init__(self, socket_path: Path = DEFAULT_SOCKET_PATH) -> None:
        self._socket_path = socket_path

    def submit(self, request: str) -> None:
        try:
            send_text(request, self._socket_path)
        except (OSError, RuntimeError, ValueError) as error:
            raise VoiceAdapterError(
                f"Unable to deliver transcript to Mina service: {error}"
            ) from error


class VoiceTranscriptionRuntime:
    def __init__(
        self,
        audio: PostWakeAudioCapturePort,
        wake_word: WakeWordPort,
        speech_recognition: SpeechRecognitionPort,
        text_input: TextInputPort,
        *,
        language: str = "ca",
        silence_duration_seconds: int = 2,
    ) -> None:
        self._audio = audio
        self._input = WakeWordTriggeredAudioInput(
            audio, wake_word, silence_duration_seconds=silence_duration_seconds
        )
        self._speech_recognition = speech_recognition
        self._text_input = text_input
        self._language = language

    def process_once(self) -> bool:
        utterance = self._input.capture_utterance()
        if utterance is None:
            return False

        transcript = self._speech_recognition.transcribe(
            utterance,
            language=self._language,
        )
        if not transcript.strip():
            raise VoiceAdapterError("Speech recognition returned an empty transcript")

        self._text_input.submit(transcript)
        return True

    def close(self) -> None:
        self._audio.close()
