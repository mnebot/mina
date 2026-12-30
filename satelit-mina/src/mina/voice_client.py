"""Exchange wake-gated PCM with an already authenticated central connection."""

import asyncio
from collections.abc import Callable
import json
import logging
import time
from typing import Protocol, TypeVar
from uuid import UUID, uuid4

from websockets.asyncio.client import ClientConnection
from websockets.exceptions import ConnectionClosed

from mina.voice_capture import CaptureEvent, PostWakeCapture
from mina.voice_display_level import pcm_level
from mina.voice_display_state import VoiceDisplayState


_LOG = logging.getLogger(__name__)
_INTERACTION_ERROR = "interaction.error"
_AUDIO_CHUNK = "audio.chunk"
_ERROR_CODES = {
    "invalid_message", "audio_error", "stt_error", "model_error", "tts_error",
    "overloaded", "internal_error",
}
_T = TypeVar("_T")


class SatelliteVoiceError(RuntimeError):
    pass


class AudioSource(Protocol):
    def capture(self) -> bytes: ...

    def loss_count(self) -> int: ...


class AudioPlayer(Protocol):
    async def start(
        self, interaction_id: str, sample_rate: int, on_first_audio: Callable[[float], None],
        on_drained: Callable[[], None] | None = None,
        on_level: Callable[[float], None] | None = None,
    ) -> None: ...

    async def put(self, interaction_id: str, pcm: bytes) -> None: ...

    def finish(self, interaction_id: str) -> None: ...

    async def stop(self) -> None: ...


def _object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate field")
        result[key] = value
    return result


def _integer(value: object, minimum: int, maximum: int) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and minimum <= value <= maximum


def _control(value: str) -> dict[str, object]:
    try:
        if len(value.encode("utf-8")) > 4096:
            raise ValueError("Control message too large")
        message = json.loads(value, object_pairs_hook=_object)
        if not isinstance(message, dict):
            raise ValueError("Invalid control message")
        identifier = message.get("interaction_id")
        if (
            not isinstance(identifier, str)
            or str(UUID(identifier, version=4)) != identifier
            or not _integer(message.get("version"), 1, 1)
        ):
            raise ValueError("Invalid control header")
        kind = message.get("type")
        header = {"version", "type", "interaction_id"}
        if kind == "audio.output.start":
            valid = (
                set(message) == header | {"sample_rate_hz", "channels", "encoding"}
                and _integer(message["sample_rate_hz"], 8000, 96000)
                and _integer(message["channels"], 1, 1)
                and message["encoding"] == "pcm_s16le"
            )
        elif kind == _AUDIO_CHUNK:
            valid = (
                set(message) == header | {"stream", "sequence", "byte_length"}
                and message["stream"] == "output"
                and _integer(message["sequence"], 0, 4294967295)
                and _integer(message["byte_length"], 2, 32000)
                and message["byte_length"] % 2 == 0
            )
        elif kind == "response.end":
            valid = set(message) == header
        elif kind == _INTERACTION_ERROR:
            valid = set(message) == header | {"code"} and message["code"] in _ERROR_CODES
        else:
            valid = False
        if not valid:
            raise ValueError("Invalid control message")
        return message
    except (ValueError, TypeError, UnicodeError):
        raise SatelliteVoiceError("Invalid central voice message") from None


async def _in_thread(function: Callable[[], _T]) -> _T:
    task = asyncio.create_task(asyncio.to_thread(function))
    try:
        return await asyncio.shield(task)
    except asyncio.CancelledError:
        await task
        raise


class SatelliteVoiceClient:
    def __init__(
        self, source: AudioSource, capture: PostWakeCapture, player: AudioPlayer,
        *, display: VoiceDisplayState | None = None,
    ) -> None:
        self._source = source
        self._capture = capture
        self._player = player
        self._display = display
        self._current: str | None = None
        self._known: set[str] = set()
        self._stage = "idle"
        self._input_sequence = 0
        self._output_sequence = 0
        self._loss_count = 0
        self._wake_detected_at: float | None = None
        self._speech_ended_at: float | None = None
        self._send_lock = asyncio.Lock()

    def _record_first_audio(self, identifier: str, played_at: float) -> None:
        if (
            identifier == self._current
            and self._wake_detected_at is not None
            and self._speech_ended_at is not None
        ):
            _LOG.info(
                "Voice first audio interaction_id=%s end_of_speech_to_first_audio=%.3f "
                "wake_to_first_audio=%.3f",
                identifier,
                max(0.0, played_at - self._speech_ended_at),
                max(0.0, played_at - self._wake_detected_at),
            )
            if self._display is not None:
                delay = played_at - time.monotonic()
                if delay > 0:
                    asyncio.get_running_loop().call_later(delay, self._display.speaking, identifier)
                else:
                    self._display.speaking(identifier)

    def _record_playback_drained(self, identifier: str) -> None:
        if self._display is not None:
            self._display.finished(identifier)

    async def _send(
        self, connection: ClientConnection, kind: str, identifier: str,
        pcm: bytes | None = None, **fields: object,
    ) -> None:
        control = {"version": 1, "type": kind, "interaction_id": identifier, **fields}
        async with self._send_lock:
            await connection.send(json.dumps(control))
            if pcm is not None:
                await connection.send(pcm)

    async def _start_interaction(
        self, connection: ClientConnection, loss_count: int, detected_at: float
    ) -> None:
        if len(self._known) >= 4096:
            raise SatelliteVoiceError("Voice connection interaction limit reached")
        previous = self._current
        identifier = str(uuid4())
        self._current = identifier
        self._known.add(identifier)
        self._stage = "capturing"
        self._input_sequence = 0
        self._output_sequence = 0
        self._loss_count = loss_count
        self._wake_detected_at = detected_at
        self._speech_ended_at = None
        if self._display is not None:
            self._display.listening(identifier)
        _LOG.info("Voice wake detected interaction_id=%s", identifier)
        await self._player.stop()
        if previous is not None:
            await self._send(connection, "interaction.cancel", previous)
        await self._send(connection, "interaction.start", identifier)

    async def _abort_lost_audio(self, connection: ClientConnection) -> None:
        if self._current is None:
            raise SatelliteVoiceError("Voice capture is out of sequence")
        await self._send(connection, _INTERACTION_ERROR, self._current, code="audio_error")
        self._stage = "finished"
        self._capture.reset()
        if self._display is not None:
            self._display.failed(self._current)
        _LOG.warning("Microphone audio was lost during an interaction")

    async def _capture_event(
        self, connection: ClientConnection, event: CaptureEvent, loss_count: int
    ) -> bool:
        if event.kind == "start":
            await self._start_interaction(connection, loss_count, time.monotonic())
            return True
        if self._stage == "finished":
            self._capture.reset()
            return False
        if self._current is None or self._stage != "capturing":
            raise SatelliteVoiceError("Voice capture is out of sequence")
        if self._source.loss_count() != self._loss_count:
            await self._abort_lost_audio(connection)
            return False
        if event.kind == "audio":
            await self._send(
                connection, _AUDIO_CHUNK, self._current, event.pcm,
                stream="input", sequence=self._input_sequence, byte_length=len(event.pcm),
            )
            self._input_sequence += 1
        elif event.kind == "end":
            self._speech_ended_at = time.monotonic()
            _LOG.info(
                "Voice speech end interaction_id=%s wake_to_speech_end=%.3f",
                self._current,
                max(0.0, self._speech_ended_at - self._wake_detected_at)
                if self._wake_detected_at is not None
                else 0.0,
            )
            self._stage = "waiting"
            if self._display is not None:
                self._display.thinking(self._current)
            await self._send(connection, "input.end", self._current)
        elif event.kind == "empty":
            self._stage = "finished"
            if self._display is not None:
                self._display.failed(self._current)
            await self._send(connection, _INTERACTION_ERROR, self._current, code="audio_error")
            _LOG.warning("No speech detected after wake word")
        else:
            raise SatelliteVoiceError("Invalid voice capture event")
        return True

    async def _capture_audio(self, connection: ClientConnection) -> None:
        while True:
            frame = await _in_thread(self._source.capture)
            if self._display is not None and self._stage == "capturing" and self._current is not None:
                self._display.input_level(self._current, pcm_level(frame))
            if self._stage == "capturing" and self._source.loss_count() != self._loss_count:
                await self._abort_lost_audio(connection)
                continue
            loss_before_detection = self._source.loss_count()
            events = await _in_thread(lambda frame=frame: self._capture.process(frame))
            for event in events:
                if not await self._capture_event(connection, event, loss_before_detection):
                    break

    async def _receive_chunk(
        self, connection: ClientConnection, identifier: str, control: dict[str, object]
    ) -> None:
        pcm = await connection.recv()
        if not isinstance(pcm, bytes) or len(pcm) != control["byte_length"]:
            raise SatelliteVoiceError("Invalid voice audio frame")
        if identifier != self._current:
            return
        if self._stage != "playing" or control["sequence"] != self._output_sequence:
            raise SatelliteVoiceError("Voice audio arrived out of sequence")
        self._output_sequence += 1
        await self._player.put(identifier, pcm)

    async def _start_playback(self, identifier: str, control: dict[str, object]) -> None:
        if self._stage != "waiting":
            raise SatelliteVoiceError("Voice output arrived out of sequence")
        first_audio = lambda played_at: self._record_first_audio(identifier, played_at)
        if self._display is None:
            await self._player.start(identifier, int(control["sample_rate_hz"]), first_audio)
        else:
            await self._player.start(
                identifier, int(control["sample_rate_hz"]), first_audio,
                lambda: self._record_playback_drained(identifier),
                self._display.output_level_sink(identifier),
            )
        if identifier != self._current:
            await self._player.stop()
            return
        self._stage = "playing"

    async def _handle_response_error(self, identifier: str, code: object) -> None:
        await self._player.stop()
        if identifier == self._current:
            self._stage = "finished"
            if self._display is not None:
                self._display.failed(identifier)
            _LOG.warning("Central voice interaction failed: %s", code)

    async def _response_control(
        self, connection: ClientConnection, identifier: str, control: dict[str, object]
    ) -> None:
        kind = control["type"]
        if kind == _AUDIO_CHUNK:
            await self._receive_chunk(connection, identifier, control)
        elif identifier != self._current:
            return
        elif kind == "audio.output.start":
            await self._start_playback(identifier, control)
        elif kind == "response.end":
            if self._stage != "playing":
                raise SatelliteVoiceError("Voice response ended out of sequence")
            self._player.finish(identifier)
            self._stage = "finished"
        elif kind == _INTERACTION_ERROR:
            await self._handle_response_error(identifier, control["code"])

    async def _receive_audio(self, connection: ClientConnection) -> None:
        async for message in connection:
            if not isinstance(message, str):
                raise SatelliteVoiceError("Unexpected binary voice message")
            control = _control(message)
            identifier = control["interaction_id"]
            if not isinstance(identifier, str) or identifier not in self._known:
                raise SatelliteVoiceError("Unknown voice interaction")
            await self._response_control(connection, identifier, control)

    async def run(self, connection: ClientConnection) -> None:
        self._capture.reset()
        self._current = None
        self._known.clear()
        self._stage = "idle"
        self._wake_detected_at = None
        self._speech_ended_at = None
        tasks = [
            asyncio.create_task(self._capture_audio(connection)),
            asyncio.create_task(self._receive_audio(connection)),
        ]
        try:
            done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            for task in done:
                task.result()
        except ConnectionClosed:
            raise SatelliteVoiceError("Central voice connection closed") from None
        finally:
            for task in tasks:
                if not task.done():
                    task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            self._capture.reset()
            await self._player.stop()
