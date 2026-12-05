from threading import Event

from mina.voice import VoiceRuntime


class RecordingAudio:
    def __init__(self, events: list[str]) -> None:
        self.events = events

    def capture(self) -> bytes:
        self.events.append("capture")
        return b"voice-request"


class RecordingWakeWord:
    def __init__(self, events: list[str]) -> None:
        self.events = events

    def is_detected(self, audio: bytes) -> bool:
        self.events.append("wake-word")
        return audio == b"voice-request"


class RecordingSpeechRecognition:
    def __init__(self, events: list[str]) -> None:
        self.events = events

    def transcribe(self, audio: bytes, *, language: str) -> str:
        self.events.append(f"stt:{language}")
        return "encén el llum"


class RecordingSpeechSynthesis:
    def __init__(self, events: list[str]) -> None:
        self.events = events

    def synthesize(self, text: str, *, language: str) -> bytes:
        self.events.append(f"tts:{language}:{text}")
        return b"spoken-response"


class RecordingPlayback:
    def __init__(self, events: list[str]) -> None:
        self.events = events
        self.played = Event()

    def play(self, audio: bytes) -> None:
        self.events.append("playback")
        self.played.set()


def test_voice_runtime_connects_input_core_and_spoken_output_in_order() -> None:
    events: list[str] = []
    playback = RecordingPlayback(events)
    runtime = VoiceRuntime(
        RecordingAudio(events),
        RecordingWakeWord(events),
        RecordingSpeechRecognition(events),
        RecordingSpeechSynthesis(events),
        playback,
    )

    try:
        assert runtime.process_once() is True
        assert playback.played.wait(timeout=2)
    finally:
        runtime.close(timeout=2)

    assert events == [
        "capture",
        "wake-word",
        "stt:ca",
        "tts:ca:He rebut: encén el llum",
        "playback",
    ]
