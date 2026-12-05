from queue import Empty, Queue
from threading import Event

import pytest

from mina.voice import (
    QueuedSpeechOutput,
    VoiceAdapterError,
    VoiceOutputQueueFull,
)


class RecordingSynthesis:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str]] = []

    def synthesize(self, text: str, *, language: str) -> bytes:
        self.calls.append((text, language))
        return text.encode("utf-8")


class RecordingPlayback:
    def __init__(self) -> None:
        self.audio: list[bytes] = []
        self.played = Event()

    def play(self, audio: bytes) -> None:
        self.audio.append(audio)
        self.played.set()


class BlockingSynthesis:
    def __init__(self) -> None:
        self.started = Event()
        self.release = Event()

    def synthesize(self, text: str, *, language: str) -> bytes:
        self.started.set()
        if not self.release.wait(timeout=2):
            raise VoiceAdapterError("synthesis test timed out")
        return text.encode("utf-8")


class FailingSynthesis:
    def synthesize(self, text: str, *, language: str) -> bytes:
        if text == "synthesis failure":
            raise VoiceAdapterError("synthesis failed")
        return text.encode("utf-8")


class FailingPlayback:
    def play(self, audio: bytes) -> None:
        if audio == b"playback failure":
            raise VoiceAdapterError("playback failed")


def test_queued_speech_output_synthesizes_in_catalan_and_plays() -> None:
    synthesis = RecordingSynthesis()
    playback = RecordingPlayback()
    output = QueuedSpeechOutput(synthesis, playback)

    try:
        output.send("He rebut: hola")
        assert playback.played.wait(timeout=2)
    finally:
        output.close(timeout=2)

    assert synthesis.calls == [("He rebut: hola", "ca")]
    assert playback.audio == [b"He rebut: hola"]


def test_send_is_non_blocking_and_queue_saturation_is_reported() -> None:
    synthesis = BlockingSynthesis()
    output = QueuedSpeechOutput(
        synthesis,
        RecordingPlayback(),
        queue_capacity=1,
    )

    try:
        output.send("first")
        assert synthesis.started.wait(timeout=2)
        output.send("second")
        with pytest.raises(VoiceOutputQueueFull, match="queue is full"):
            output.send("third")
    finally:
        synthesis.release.set()
        output.close(timeout=2)


def test_speech_and_playback_failures_are_reported_and_worker_continues() -> None:
    reported: Queue[VoiceAdapterError] = Queue()
    playback = RecordingPlayback()
    output = QueuedSpeechOutput(
        FailingSynthesis(),
        FailingPlayback(),
        error_handler=reported.put,
    )

    try:
        output.send("synthesis failure")
        output.send("playback failure")
        errors: list[VoiceAdapterError] = []
        for _ in range(2):
            try:
                errors.append(reported.get(timeout=2))
            except Empty as error:
                pytest.fail(f"Expected adapter error was not reported: {error}")
        assert [str(error) for error in errors] == [
            "synthesis failed",
            "playback failed",
        ]
    finally:
        output.close(timeout=2)
