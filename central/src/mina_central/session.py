"""Bounded per-connection voice session state, independent of transport."""

import asyncio
from collections.abc import Callable, Coroutine
from dataclasses import dataclass, field
import json
import logging
import time
from typing import Any, TypeVar

from mina_central.codec import InvalidMessage, decode_control


MAX_INPUT_BYTES = 25 * 16000 * 2
OUTPUT_QUEUE_CAPACITY = 4
MAX_INTERACTIONS_PER_SESSION = 4096
_LOG = logging.getLogger(__name__)
_T = TypeVar("_T")


class SessionFault(Exception):
    def __init__(self, code: str, interaction_id: str | None) -> None:
        super().__init__(code)
        self.code = code
        self.interaction_id = interaction_id


class SessionClosed(Exception):
    pass


class InteractionCancelled(Exception):
    pass


@dataclass(frozen=True)
class Utterance:
    interaction_id: str
    pcm: bytes
    cancelled: asyncio.Event


@dataclass(frozen=True)
class OutputFrame:
    control: dict[str, object]
    pcm: bytes | None = None


@dataclass
class _Interaction:
    identifier: str
    started_at: float = field(default_factory=time.monotonic)
    cancelled: asyncio.Event = field(default_factory=asyncio.Event)
    audio: bytearray = field(default_factory=bytearray)
    input_sequence: int = 0
    output_sequence: int = 0
    stage: str = "input"
    output_started: bool = False


class VoiceSession:
    def __init__(self) -> None:
        self._active: _Interaction | None = None
        self._last_finished: str | None = None
        self._seen_identifiers: set[str] = set()
        self._pending_length: int | None = None
        self._utterances: asyncio.Queue[Utterance] = asyncio.Queue(maxsize=1)
        self._output: asyncio.Queue[OutputFrame] = asyncio.Queue(
            maxsize=OUTPUT_QUEUE_CAPACITY
        )
        self._closed = asyncio.Event()
        self._output_lock = asyncio.Lock()

    def _require_active(self, identifier: str) -> _Interaction:
        if self._closed.is_set():
            raise SessionClosed()
        if self._active is None or self._active.identifier != identifier:
            raise SessionFault("invalid_message", identifier)
        return self._active

    def receive_text(self, text: str) -> None:
        try:
            self._receive_text(text)
        except SessionFault:
            self.close()
            raise

    def _receive_text(self, text: str) -> None:
        if self._closed.is_set():
            raise SessionClosed()
        try:
            message = decode_control(text)
        except InvalidMessage as error:
            raise SessionFault("invalid_message", error.interaction_id) from error
        identifier = message["interaction_id"]
        if self._pending_length is not None:
            raise SessionFault("invalid_message", identifier)
        kind = message["type"]
        if kind == "interaction.start":
            if self._active is not None or identifier in self._seen_identifiers:
                raise SessionFault("invalid_message", identifier)
            if len(self._seen_identifiers) >= MAX_INTERACTIONS_PER_SESSION:
                raise SessionFault("overloaded", identifier)
            self._seen_identifiers.add(identifier)
            self._active = _Interaction(identifier)
            return
        if kind == "interaction.cancel" and identifier == self._last_finished:
            return
        active = self._require_active(identifier)
        if kind in ("interaction.cancel", "interaction.error"):
            self._cancel_active()
            return
        if kind == "audio.chunk":
            if (
                active.stage != "input"
                or message["stream"] != "input"
                or message["sequence"] != active.input_sequence
            ):
                raise SessionFault("invalid_message", identifier)
            length = message["byte_length"]
            if len(active.audio) + length > MAX_INPUT_BYTES:
                raise SessionFault("audio_error", identifier)
            self._pending_length = length
            return
        if kind == "input.end" and active.stage == "input":
            if not active.audio:
                raise SessionFault("audio_error", identifier)
            _LOG.info(
                "Voice input receive interaction_id=%s duration=%.3f",
                identifier,
                time.monotonic() - active.started_at,
            )
            utterance = Utterance(identifier, bytes(active.audio), active.cancelled)
            try:
                self._utterances.put_nowait(utterance)
            except asyncio.QueueFull as error:
                raise SessionFault("overloaded", identifier) from error
            active.audio.clear()
            active.stage = "processing"
            return
        raise SessionFault("invalid_message", identifier)

    def receive_binary(self, pcm: bytes) -> None:
        try:
            self._receive_binary(pcm)
        except SessionFault:
            self.close()
            raise

    def _receive_binary(self, pcm: bytes) -> None:
        if self._closed.is_set():
            raise SessionClosed()
        active = self._active
        if active is None or self._pending_length is None:
            raise SessionFault("invalid_message", active.identifier if active else None)
        if len(pcm) != self._pending_length:
            raise SessionFault("invalid_message", active.identifier)
        active.audio.extend(pcm)
        active.input_sequence += 1
        self._pending_length = None

    def _cancel_active(self) -> None:
        active = self._active
        if active is None:
            return
        active.cancelled.set()
        active.audio.clear()
        self._pending_length = None
        self._last_finished = active.identifier
        self._active = None
        if not self._utterances.empty():
            queued = self._utterances.get_nowait()
            if queued.interaction_id != active.identifier:
                self._utterances.put_nowait(queued)

    async def _wait(
        self,
        operation: Callable[[], Coroutine[Any, Any, _T]],
        cancelled: asyncio.Event | None = None,
    ) -> _T:
        if self._closed.is_set():
            raise SessionClosed()
        if cancelled is not None and cancelled.is_set():
            raise InteractionCancelled()
        operation_task = asyncio.create_task(operation())
        closed_task = asyncio.create_task(self._closed.wait())
        cancel_task = asyncio.create_task(cancelled.wait()) if cancelled is not None else None
        tasks = [operation_task, closed_task]
        if cancel_task is not None:
            tasks.append(cancel_task)
        try:
            await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            if self._closed.is_set():
                raise SessionClosed()
            if cancelled is not None and cancelled.is_set():
                raise InteractionCancelled()
            return operation_task.result()
        finally:
            for task in tasks:
                if not task.done():
                    task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)

    async def next_utterance(self) -> Utterance:
        while True:
            utterance = await self._wait(self._utterances.get)
            if not utterance.cancelled.is_set():
                return utterance

    async def _enqueue(self, active: _Interaction, frame: OutputFrame) -> None:
        await self._wait(lambda: self._output.put(frame), active.cancelled)

    async def start_output(self, identifier: str, sample_rate_hz: int) -> None:
        async with self._output_lock:
            active = self._require_active(identifier)
            if active.stage != "processing" or active.output_started:
                raise SessionFault("invalid_message", identifier)
            control = {
                "version": 1,
                "type": "audio.output.start",
                "interaction_id": identifier,
                "sample_rate_hz": sample_rate_hz,
                "channels": 1,
                "encoding": "pcm_s16le",
            }
            try:
                decode_control(json.dumps(control))
            except InvalidMessage as error:
                raise SessionFault("tts_error", identifier) from error
            await self._enqueue(active, OutputFrame(control))
            active.output_started = True

    async def send_audio(self, identifier: str, pcm: bytes) -> None:
        async with self._output_lock:
            active = self._require_active(identifier)
            if active.stage != "processing" or not active.output_started:
                raise SessionFault("invalid_message", identifier)
            if len(pcm) < 2 or len(pcm) > 32000 or len(pcm) % 2:
                raise SessionFault("tts_error", identifier)
            control = {
                "version": 1,
                "type": "audio.chunk",
                "interaction_id": identifier,
                "stream": "output",
                "sequence": active.output_sequence,
                "byte_length": len(pcm),
            }
            await self._enqueue(active, OutputFrame(control, pcm))
            active.output_sequence += 1

    async def finish_output(self, identifier: str) -> None:
        async with self._output_lock:
            active = self._require_active(identifier)
            if active.stage != "processing" or not active.output_started:
                raise SessionFault("invalid_message", identifier)
            await self._enqueue(active, OutputFrame({
                "version": 1, "type": "response.end", "interaction_id": identifier
            }))
            active.stage = "draining"

    async def fail_interaction(self, identifier: str, code: str) -> None:
        async with self._output_lock:
            active = self._require_active(identifier)
            if active.stage != "processing":
                raise SessionFault("invalid_message", identifier)
            control = {
                "version": 1,
                "type": "interaction.error",
                "interaction_id": identifier,
                "code": code,
            }
            try:
                decode_control(json.dumps(control))
            except InvalidMessage as error:
                raise SessionFault("invalid_message", identifier) from error
            await self._enqueue(active, OutputFrame(control))
            active.stage = "draining"

    async def next_output(self) -> OutputFrame:
        while True:
            frame = await self._wait(self._output.get)
            identifier = frame.control["interaction_id"]
            if self._active is None or self._active.identifier != identifier:
                continue
            if frame.control["type"] in ("response.end", "interaction.error"):
                self._last_finished = self._active.identifier
                self._active = None
            return frame

    def can_send(self, frame: OutputFrame) -> bool:
        if self._closed.is_set():
            return False
        identifier = frame.control["interaction_id"]
        if frame.control["type"] in ("response.end", "interaction.error"):
            return identifier == self._last_finished
        return self._active is not None and self._active.identifier == identifier

    def close(self) -> None:
        if self._closed.is_set():
            return
        self._closed.set()
        self._cancel_active()
        while not self._utterances.empty():
            self._utterances.get_nowait()
        while not self._output.empty():
            self._output.get_nowait()
