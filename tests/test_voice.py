from typing import Optional

from mina.voice import VoiceInputPipeline


class RecordingInput:
    def __init__(self) -> None:
        self.requests: list[str] = []

    def submit(self, request: str) -> None:
        self.requests.append(request)


class FakeAudio:
    def capture(self) -> bytes:
        return b"audio-segment"


class FakeWakeWord:
    def __init__(self, detected: bool) -> None:
        self.detected = detected
        self.audio: Optional[bytes] = None

    def is_detected(self, audio: bytes) -> bool:
        self.audio = audio
        return self.detected


class FakeSpeechRecognition:
    def __init__(self) -> None:
        self.audio: Optional[bytes] = None
        self.language: Optional[str] = None

    def transcribe(self, audio: bytes, *, language: str) -> str:
        self.audio = audio
        self.language = language
        return "encén el llum"


def test_voice_input_transcribes_detected_wake_word_in_catalan() -> None:
    audio = FakeAudio()
    wake_word = FakeWakeWord(detected=True)
    speech_recognition = FakeSpeechRecognition()
    text_input = RecordingInput()
    pipeline = VoiceInputPipeline(audio, wake_word, speech_recognition, text_input)

    assert pipeline.process_once() is True

    assert wake_word.audio == b"audio-segment"
    assert speech_recognition.audio == b"audio-segment"
    assert speech_recognition.language == "ca"
    assert text_input.requests == ["encén el llum"]


def test_voice_input_does_not_transcribe_without_wake_word() -> None:
    speech_recognition = FakeSpeechRecognition()
    text_input = RecordingInput()
    pipeline = VoiceInputPipeline(
        FakeAudio(),
        FakeWakeWord(detected=False),
        speech_recognition,
        text_input,
    )

    assert pipeline.process_once() is False

    assert speech_recognition.audio is None
    assert text_input.requests == []
