from typing import Optional

from mina.voice import VoiceInputPipeline, WakeWordTriggeredAudioInput


class RecordingInput:
    def __init__(self) -> None:
        self.requests: list[str] = []

    def submit(self, request: str) -> None:
        self.requests.append(request)


class FakeAudio:
    def __init__(self) -> None:
        self.capture_options: Optional[tuple[int, int, int]] = None

    def capture(self) -> bytes:
        return b"wake-word-audio"

    def capture_utterance(
        self,
        *,
        silence_duration_seconds: int = 2,
        max_duration_seconds: int = 25,
        silence_threshold: int = 500,
    ) -> bytes:
        self.capture_options = (
            silence_duration_seconds,
            max_duration_seconds,
            silence_threshold,
        )
        return b"post-wake-utterance"

    def close(self) -> None:
        pass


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

    assert wake_word.audio == b"wake-word-audio"
    assert speech_recognition.audio == b"wake-word-audio"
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


def test_wake_word_input_returns_only_the_separate_post_wake_utterance() -> None:
    audio = FakeAudio()
    wake_word = FakeWakeWord(detected=True)
    input_audio = WakeWordTriggeredAudioInput(audio, wake_word)

    assert input_audio.capture_utterance() == b"post-wake-utterance"
    assert wake_word.audio == b"wake-word-audio"
    assert audio.capture_options == (2, 25, 500)


def test_wake_word_input_does_not_capture_utterance_without_detection() -> None:
    input_audio = WakeWordTriggeredAudioInput(
        FakeAudio(),
        FakeWakeWord(detected=False),
    )

    assert input_audio.capture_utterance() is None
