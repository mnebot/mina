import socket
from pathlib import Path
from threading import Event, Thread
from typing import Optional

import pytest

import mina.transcription as transcription_module
from mina.service import serve
from mina.transcription import MinaServiceTextInput, VoiceTranscriptionRuntime
from mina.voice import VoiceAdapterError


class RecordingAudio:
    def __init__(self, events: list[str]) -> None:
        self.events = events
        self.closed = False
        self.capture_options: Optional[tuple[int, int, int]] = None

    def capture(self) -> bytes:
        self.events.append("capture-wake")
        return b"wake-word-block"

    def capture_utterance(
        self,
        *,
        silence_duration_seconds: int = 2,
        max_duration_seconds: int = 25,
        silence_threshold: int = 500,
    ) -> bytes:
        self.events.append("capture-utterance")
        self.capture_options = (
            silence_duration_seconds,
            max_duration_seconds,
            silence_threshold,
        )
        return b"utterance-without-wake-word"

    def close(self) -> None:
        self.closed = True
        self.events.append("close-audio")


class RecordingWakeWord:
    def __init__(self, events: list[str], detected: bool) -> None:
        self.events = events
        self.detected = detected
        self.audio: Optional[bytes] = None

    def is_detected(self, audio: bytes) -> bool:
        self.events.append("wake-word")
        self.audio = audio
        return self.detected


class RecordingSpeechRecognition:
    def __init__(self, events: list[str]) -> None:
        self.events = events
        self.audio: Optional[bytes] = None
        self.language: Optional[str] = None

    def transcribe(self, audio: bytes, *, language: str) -> str:
        self.events.append("transcribe")
        self.audio = audio
        self.language = language
        return "encén el llum"


class RecordingTextInput:
    def __init__(self, events: list[str]) -> None:
        self.events = events
        self.requests: list[str] = []

    def submit(self, request: str) -> None:
        self.events.append("submit")
        self.requests.append(request)


def test_transcription_runtime_sends_only_post_wake_catalan_transcript() -> None:
    events: list[str] = []
    audio = RecordingAudio(events)
    wake_word = RecordingWakeWord(events, detected=True)
    speech_recognition = RecordingSpeechRecognition(events)
    text_input = RecordingTextInput(events)
    runtime = VoiceTranscriptionRuntime(
        audio,
        wake_word,
        speech_recognition,
        text_input,
    )

    try:
        assert runtime.process_once() is True
    finally:
        runtime.close()

    assert wake_word.audio == b"wake-word-block"
    assert speech_recognition.audio == b"utterance-without-wake-word"
    assert speech_recognition.language == "ca"
    assert text_input.requests == ["encén el llum"]
    assert audio.capture_options == (2, 25, 500)
    assert events == [
        "capture-wake",
        "wake-word",
        "capture-utterance",
        "transcribe",
        "submit",
        "close-audio",
    ]
    assert audio.closed is True


def test_transcription_runtime_does_not_transcribe_without_wake_word() -> None:
    events: list[str] = []
    audio = RecordingAudio(events)
    speech_recognition = RecordingSpeechRecognition(events)
    text_input = RecordingTextInput(events)
    runtime = VoiceTranscriptionRuntime(
        audio,
        RecordingWakeWord(events, detected=False),
        speech_recognition,
        text_input,
    )

    try:
        assert runtime.process_once() is False
    finally:
        runtime.close()

    assert speech_recognition.audio is None
    assert text_input.requests == []


def test_transcription_runtime_supports_auto_language_and_longer_pause() -> None:
    audio = RecordingAudio([])
    recognition = RecordingSpeechRecognition([])
    runtime = VoiceTranscriptionRuntime(
        audio,
        RecordingWakeWord([], detected=True),
        recognition,
        RecordingTextInput([]),
        language="auto",
        silence_duration_seconds=3,
    )

    assert runtime.process_once() is True
    assert recognition.language == "auto"
    assert audio.capture_options == (3, 25, 500)


def test_transcription_runtime_uses_mina_text_client_without_voice_output(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    requests: list[tuple[str, Path]] = []

    def record_request(request: str, socket_path: Path) -> str:
        requests.append((request, socket_path))
        return "Core response"

    monkeypatch.setattr(transcription_module, "send_text", record_request)
    events: list[str] = []
    socket_path = tmp_path / "mina.sock"
    runtime = VoiceTranscriptionRuntime(
        RecordingAudio(events),
        RecordingWakeWord(events, detected=True),
        RecordingSpeechRecognition(events),
        MinaServiceTextInput(socket_path),
    )

    try:
        assert runtime.process_once() is True
    finally:
        runtime.close()

    assert requests == [("encén el llum", socket_path)]
    assert events == [
        "capture-wake",
        "wake-word",
        "capture-utterance",
        "transcribe",
        "close-audio",
    ]


def test_service_text_input_reports_delivery_failures(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    def fail_to_send(_request: str, _socket_path: Path) -> str:
        del _request, _socket_path
        raise OSError("socket unavailable")

    monkeypatch.setattr(transcription_module, "send_text", fail_to_send)

    with pytest.raises(VoiceAdapterError, match="socket unavailable"):
        MinaServiceTextInput(tmp_path / "mina.sock").submit("encén el llum")


def test_runtime_does_not_report_success_when_mina_delivery_fails(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    def fail_to_send(_request: str, _socket_path: Path) -> str:
        del _request, _socket_path
        raise OSError("socket unavailable")

    monkeypatch.setattr(transcription_module, "send_text", fail_to_send)
    runtime = VoiceTranscriptionRuntime(
        RecordingAudio([]),
        RecordingWakeWord([], detected=True),
        RecordingSpeechRecognition([]),
        MinaServiceTextInput(tmp_path / "mina.sock"),
    )

    try:
        with pytest.raises(VoiceAdapterError, match="socket unavailable"):
            runtime.process_once()
    finally:
        runtime.close()


@pytest.mark.skipif(not hasattr(socket, "AF_UNIX"), reason="Unix sockets unavailable")
def test_service_text_input_submits_to_existing_mina_service(
    tmp_path: Path,
) -> None:
    socket_path = tmp_path / "mina.sock"
    ready_event = Event()
    stop_event = Event()
    server = Thread(
        target=serve,
        args=(socket_path,),
        kwargs={"stop_event": stop_event, "ready_event": ready_event},
        daemon=True,
    )
    server.start()
    try:
        assert ready_event.wait(timeout=2)
        MinaServiceTextInput(socket_path).submit("encén el llum")
    finally:
        stop_event.set()
        server.join(timeout=2)

    assert server.is_alive() is False


@pytest.mark.skipif(not hasattr(socket, "AF_UNIX"), reason="Unix sockets unavailable")
def test_transcription_runtime_delivers_fake_utterance_to_mina_service(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    socket_path = tmp_path / "mina.sock"
    ready_event = Event()
    stop_event = Event()
    server = Thread(
        target=serve,
        args=(socket_path,),
        kwargs={"stop_event": stop_event, "ready_event": ready_event},
        daemon=True,
    )
    server.start()

    requests: list[str] = []
    send_text = transcription_module.send_text

    def record_request(request: str, path: Path) -> str:
        requests.append(request)
        return send_text(request, path)

    monkeypatch.setattr(transcription_module, "send_text", record_request)
    events: list[str] = []
    runtime = VoiceTranscriptionRuntime(
        RecordingAudio(events),
        RecordingWakeWord(events, detected=True),
        RecordingSpeechRecognition(events),
        MinaServiceTextInput(socket_path),
    )
    try:
        assert ready_event.wait(timeout=2)
        assert runtime.process_once() is True
    finally:
        runtime.close()
        stop_event.set()
        server.join(timeout=2)

    assert server.is_alive() is False
    assert requests == ["encén el llum"]
    assert events == [
        "capture-wake",
        "wake-word",
        "capture-utterance",
        "transcribe",
        "close-audio",
    ]
