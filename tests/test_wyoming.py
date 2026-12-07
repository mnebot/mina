from typing import Optional, Sequence

import pytest
from wyoming.asr import Transcribe, Transcript
from wyoming.audio import AudioChunk, AudioStart, AudioStop
from wyoming.error import Error
from wyoming.event import Event

import mina.wyoming as wyoming_module
from mina.audio import CHANNELS, SAMPLE_RATE, SAMPLE_WIDTH
from mina.voice import VoiceAdapterError
from mina.wyoming import WyomingSpeechRecognition


class FakeWyomingClient:
    def __init__(
        self,
        host: str,
        port: int,
        *,
        connect_timeout: float,
        read_timeout: float,
        responses: Sequence[Event],
    ) -> None:
        self.host = host
        self.port = port
        self.connect_timeout = connect_timeout
        self.read_timeout = read_timeout
        self.responses = list(responses)
        self.sent_events: list[Event] = []
        self.closed = False

    async def __aenter__(self) -> "FakeWyomingClient":
        return self

    async def __aexit__(
        self,
        _exc_type: Optional[type[BaseException]],
        _exc_value: Optional[BaseException],
        _traceback: Optional[object],
    ) -> None:
        del _exc_type, _exc_value, _traceback
        self.closed = True

    async def write_event(self, event: Event) -> None:
        self.sent_events.append(event)

    async def read_event(self) -> Optional[Event]:
        if not self.responses:
            return None
        return self.responses.pop(0)


def install_fake_client(
    monkeypatch: pytest.MonkeyPatch,
    *,
    responses: Sequence[Event],
) -> list[FakeWyomingClient]:
    clients: list[FakeWyomingClient] = []

    def create_client(
        host: str,
        port: int,
        *,
        connect_timeout: float,
        read_timeout: float,
    ) -> FakeWyomingClient:
        client = FakeWyomingClient(
            host,
            port,
            connect_timeout=connect_timeout,
            read_timeout=read_timeout,
            responses=responses,
        )
        clients.append(client)
        return client

    monkeypatch.setattr(wyoming_module, "AsyncTcpClient", create_client)
    return clients


def test_wyoming_transcription_sends_catalan_pcm_and_returns_transcript(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    clients = install_fake_client(
        monkeypatch,
        responses=[Transcript(text="encén el llum", language="ca").event()],
    )
    audio = b"\x01\x00" * 1280

    transcript = WyomingSpeechRecognition("wyoming.local", 10300).transcribe(
        audio,
        language="ca",
    )

    client = clients[0]
    assert transcript == "encén el llum"
    assert Transcribe.from_event(client.sent_events[0]).language == "ca"
    assert AudioStart.from_event(client.sent_events[1]) == AudioStart(
        rate=SAMPLE_RATE,
        width=SAMPLE_WIDTH,
        channels=CHANNELS,
    )
    assert AudioChunk.from_event(client.sent_events[2]).audio == audio
    assert isinstance(AudioStop.from_event(client.sent_events[3]), AudioStop)
    assert client.closed is True


def test_wyoming_server_errors_are_reported(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    install_fake_client(
        monkeypatch,
        responses=[Error(text="Catalan model is unavailable").event()],
    )

    with pytest.raises(VoiceAdapterError, match="Catalan model is unavailable"):
        WyomingSpeechRecognition("wyoming.local", 10300).transcribe(
            b"utterance",
            language="ca",
        )


def test_wyoming_connection_failures_are_reported(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class RefusedClient(FakeWyomingClient):
        def __init__(
            self,
            host: str,
            port: int,
            *,
            connect_timeout: float,
            read_timeout: float,
        ) -> None:
            super().__init__(
                host,
                port,
                connect_timeout=connect_timeout,
                read_timeout=read_timeout,
                responses=[],
            )

        async def __aenter__(self) -> "RefusedClient":
            raise ConnectionRefusedError("connection refused")

    monkeypatch.setattr(wyoming_module, "AsyncTcpClient", RefusedClient)

    with pytest.raises(VoiceAdapterError, match="Unable to reach Wyoming"):
        WyomingSpeechRecognition("wyoming.local", 10300).transcribe(
            b"utterance",
            language="ca",
        )


def test_wyoming_disconnect_before_transcript_is_reported(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    install_fake_client(monkeypatch, responses=[])

    with pytest.raises(VoiceAdapterError, match="before returning a transcript"):
        WyomingSpeechRecognition("wyoming.local", 10300).transcribe(
            b"utterance",
            language="ca",
        )


def test_wyoming_rejects_empty_utterances_without_connecting() -> None:
    with pytest.raises(VoiceAdapterError, match="empty utterance"):
        WyomingSpeechRecognition("wyoming.local", 10300).transcribe(
            b"",
            language="ca",
        )
