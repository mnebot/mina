"""Coordinate bounded, cancellable central voice interactions."""

import asyncio
from collections.abc import Callable, Iterator
from functools import partial
import logging
import re
import time
from typing import TypeVar

import emoji

from mina_central.ollama import LocalOllama, OllamaError, OllamaStats
from mina_central.session import (
    InteractionCancelled,
    SessionClosed,
    SessionFault,
    Utterance,
    VoiceSession,
)
from mina_central.stt import CatalanSpeechRecognition, SpeechRecognitionError
from mina_central.tts import CatalanSpeechSynthesis, SpeechChunk, SpeechSynthesisError


_LOG = logging.getLogger(__name__)
_SYSTEM = (
    "Respon exclusivament en català, en una o dues frases curtes. "
    "No facis llistes ni usis format Markdown, emojis o emoticones."
)
_MAX_CONTEXT = 16000
_MAX_RESPONSE = 16000
_SEGMENT_LIMIT = 400
_SENTENCE = re.compile(r"[.!?;](?:\s+|$)|\n")
_EMOTICON = re.compile(r"(?<!\w)[:;=8][-^']?[)(/DPp](?!\w)")
_SAFE_DONE_REASON = re.compile(r"^[A-Za-z0-9_-]{1,32}$")
_T = TypeVar("_T")


SYSTEM_PROMPT = _SYSTEM


def _without_emoticons(text: str) -> str:
    return _EMOTICON.sub("", emoji.replace_emoji(text, replace=""))


strip_emoticons = _without_emoticons


def _ready_segment(text: str, *, final: bool = False) -> tuple[str, str] | None:
    match = _SENTENCE.search(text)
    if match is not None and match.end() <= _SEGMENT_LIMIT:
        end = match.end()
    elif len(text) >= _SEGMENT_LIMIT:
        end = text.rfind(" ", 0, _SEGMENT_LIMIT + 1)
        if end < _SEGMENT_LIMIT // 2:
            end = _SEGMENT_LIMIT
    elif final and text:
        end = len(text)
    else:
        return None
    return text[:end], text[end:]


ready_segment = _ready_segment


def _log_model_stats(identifier: str, stats: OllamaStats) -> None:
    parts: list[str] = []
    for label, value in (
        ("load_duration_ms", stats.load_duration_ns),
        ("prompt_eval_duration_ms", stats.prompt_eval_duration_ns),
        ("eval_duration_ms", stats.eval_duration_ns),
        ("total_duration_ms", stats.total_duration_ns),
    ):
        if value is not None:
            parts.append(f"{label}={value / 1_000_000:.1f}")
    if stats.prompt_eval_count is not None:
        parts.append(f"prompt_eval_count={stats.prompt_eval_count}")
    if stats.eval_count is not None:
        parts.append(f"eval_count={stats.eval_count}")
    if stats.done_reason is not None:
        reason = (
            stats.done_reason
            if _SAFE_DONE_REASON.match(stats.done_reason)
            else "other"
        )
        parts.append(f"done_reason={reason}")
    if parts:
        _LOG.info("Voice model stats interaction_id=%s %s", identifier, " ".join(parts))


async def _in_thread(function: Callable[[], _T]) -> _T:
    task = asyncio.create_task(asyncio.to_thread(function))
    try:
        return await asyncio.shield(task)
    except asyncio.CancelledError:
        try:
            await task
        except (SpeechRecognitionError, SpeechSynthesisError, OSError, RuntimeError):
            _LOG.warning("A cancelled voice operation failed")
        raise


class VoicePipeline:
    def __init__(
        self,
        recognition: CatalanSpeechRecognition,
        model: LocalOllama,
        synthesis: CatalanSpeechSynthesis,
        *,
        log_conversation: bool = False,
    ) -> None:
        self._recognition = recognition
        self._model = model
        self._synthesis = synthesis
        self._log_conversation = log_conversation
        self._stt_lock = asyncio.Lock()
        self._tts_lock = asyncio.Lock()

    async def _speak(self, session: VoiceSession, identifier: str, text: str, started: bool) -> bool:
        if not text.strip():
            return started
        if self._log_conversation:
            _LOG.info("Voice output interaction_id=%s text=%r", identifier, text)
        began = time.monotonic()
        async with self._tts_lock:
            chunks: Iterator[SpeechChunk] = self._synthesis.synthesize(text)
            while True:
                chunk = await _in_thread(partial(next, chunks, None))
                if chunk is None:
                    return started
                if not started:
                    _LOG.info(
                        "Voice Piper first PCM interaction_id=%s duration=%.3f",
                        identifier,
                        time.monotonic() - began,
                    )
                    await session.start_output(identifier, chunk.sample_rate)
                    started = True
                await session.send_audio(identifier, chunk.pcm)

    async def _process(self, session: VoiceSession, utterance: Utterance) -> None:
        began = time.monotonic()
        async with self._stt_lock:
            transcript = await _in_thread(partial(self._recognition.transcribe, utterance.pcm))
        audio_duration = len(utterance.pcm) / (16000 * 2)
        _LOG.info(
            "Voice recognition interaction_id=%s duration=%.3f audio_duration=%.3f",
            utterance.interaction_id,
            time.monotonic() - began,
            audio_duration,
        )
        if self._log_conversation:
            _LOG.info("Voice input interaction_id=%s text=%r", utterance.interaction_id, transcript)
        if len(_SYSTEM) + len(transcript) > _MAX_CONTEXT:
            raise OllamaError("Recognized text exceeds the context limit")
        messages = [
            {"role": "system", "content": _SYSTEM},
            {"role": "user", "content": transcript},
        ]
        response_length = 0
        pending = ""
        started = False
        model_began = time.monotonic()
        first_fragment = True
        first_segment = True
        on_stats = partial(_log_model_stats, utterance.interaction_id)
        fragments = (
            self._model.stream(messages, on_stats=on_stats)
            if isinstance(self._model, LocalOllama)
            else self._model.stream(messages)
        )
        async for fragment in fragments:
            if first_fragment:
                _LOG.info(
                    "Voice model first fragment interaction_id=%s duration=%.3f",
                    utterance.interaction_id,
                    time.monotonic() - model_began,
                )
                first_fragment = False
            response_length += len(fragment)
            if response_length > _MAX_RESPONSE:
                raise OllamaError("Model response exceeds the limit")
            pending += fragment
            while (segment := _ready_segment(pending)) is not None:
                text, pending = segment
                text = _without_emoticons(text)
                if not text.strip():
                    continue
                if first_segment:
                    _LOG.info(
                        "Voice first synthesizable segment interaction_id=%s duration=%.3f",
                        utterance.interaction_id,
                        time.monotonic() - model_began,
                    )
                    first_segment = False
                started = await self._speak(session, utterance.interaction_id, text, started)
        while (segment := _ready_segment(pending, final=True)) is not None:
            text, pending = segment
            text = _without_emoticons(text)
            if not text.strip():
                continue
            if first_segment:
                _LOG.info(
                    "Voice first synthesizable segment interaction_id=%s duration=%.3f",
                    utterance.interaction_id,
                    time.monotonic() - model_began,
                )
                first_segment = False
            started = await self._speak(session, utterance.interaction_id, text, started)
        if not started:
            raise SpeechSynthesisError("Model returned no synthesizable speech")
        if utterance.cancelled.is_set():
            raise InteractionCancelled()
        await session.finish_output(utterance.interaction_id)

    async def _execute(self, session: VoiceSession, utterance: Utterance) -> None:
        try:
            await self._process(session, utterance)
            return
        except SpeechRecognitionError:
            code = "stt_error"
        except OllamaError:
            code = "model_error"
        except SpeechSynthesisError:
            code = "tts_error"
        except (InteractionCancelled, SessionClosed):
            return
        except SessionFault:
            if utterance.cancelled.is_set():
                return
            raise
        try:
            await session.fail_interaction(utterance.interaction_id, code)
        except (InteractionCancelled, SessionClosed):
            return
        except SessionFault:
            if not utterance.cancelled.is_set():
                raise

    async def _run_one(self, session: VoiceSession, utterance: Utterance) -> None:
        processing = asyncio.create_task(self._execute(session, utterance))
        cancelled = asyncio.create_task(utterance.cancelled.wait())
        try:
            done, _ = await asyncio.wait((processing, cancelled), return_when=asyncio.FIRST_COMPLETED)
            if cancelled in done:
                processing.cancel()
            await processing
        except asyncio.CancelledError:
            if not utterance.cancelled.is_set():
                raise
        finally:
            for task in (processing, cancelled):
                if not task.done():
                    task.cancel()
            await asyncio.gather(processing, cancelled, return_exceptions=True)

    async def run(self, session: VoiceSession) -> None:
        async with asyncio.TaskGroup() as tasks:
            try:
                while True:
                    tasks.create_task(self._run_one(session, await session.next_utterance()))
            except SessionClosed:
                return
