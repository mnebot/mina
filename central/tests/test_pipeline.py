import asyncio
import json
import logging
import threading
from types import SimpleNamespace

import httpx
import pytest

from mina_central import ollama, pipeline, stt, tts
from mina_central.session import VoiceSession


FIRST = "550e8400-e29b-41d4-a716-446655440000"
SECOND = "550e8400-e29b-41d4-a716-446655440001"


def send_utterance(session, identifier=FIRST):
    def control(kind, **fields):
        return json.dumps({"version": 1, "type": kind, "interaction_id": identifier, **fields})

    session.receive_text(control("interaction.start"))
    session.receive_text(control("audio.chunk", stream="input", sequence=0, byte_length=2))
    session.receive_binary(b"\0\0")
    session.receive_text(control("input.end"))


class Recognizer:
    def transcribe(self, pcm):
        assert pcm == b"\0\0"
        return "Bon dia"


class Synthesizer:
    def synthesize(self, text):
        yield tts.SpeechChunk(22050, text.encode("utf-16-le"))


def test_pipeline_speaks_before_model_finishes():
    async def run():
        release = asyncio.Event()
        observed = []

        class Model:
            async def stream(self, messages):
                observed.extend(messages)
                yield "Hola. "
                await release.wait()
                yield "Com estàs?"

        session = VoiceSession()
        worker = asyncio.create_task(
            pipeline.VoicePipeline(Recognizer(), Model(), Synthesizer()).run(session)
        )
        try:
            send_utterance(session)
            first = await asyncio.wait_for(session.next_output(), 2)
            second = await asyncio.wait_for(session.next_output(), 2)
            assert first.control["type"] == "audio.output.start"
            assert second.pcm.decode("utf-16-le") == "Hola. "
            assert not release.is_set()
            release.set()
            third = await asyncio.wait_for(session.next_output(), 2)
            final = await asyncio.wait_for(session.next_output(), 2)
            assert third.pcm.decode("utf-16-le") == "Com estàs?"
            assert final.control["type"] == "response.end"
            assert observed[0] == {
                "role": "system",
                "content": (
                    "Respon exclusivament en català, en una o dues frases curtes. "
                    "No facis llistes ni usis format Markdown, emojis o emoticones."
                ),
            }
            assert observed[1:] == [
                {"role": "user", "content": "Bon dia"},
            ]
        finally:
            session.close()
            await asyncio.wait_for(worker, 2)

    asyncio.run(run())


def test_pipeline_filters_emoticons_from_streamed_speech():
    async def run():
        class Model:
            async def stream(self, messages):
                yield "Bon dia "
                yield "\N{WOMAN}\N{ZERO WIDTH JOINER}"
                yield "\U0001f4bb! :) "
                yield "Tot bé \N{REGIONAL INDICATOR SYMBOL LETTER E}"
                yield "\N{REGIONAL INDICATOR SYMBOL LETTER S}."

        session = VoiceSession()
        worker = asyncio.create_task(
            pipeline.VoicePipeline(Recognizer(), Model(), Synthesizer()).run(session)
        )
        try:
            send_utterance(session)
            frames = []
            while not frames or not frames[-1].control or frames[-1].control.get("type") != "response.end":
                frames.append(await asyncio.wait_for(session.next_output(), 2))
            spoken = "".join(frame.pcm.decode("utf-16-le") for frame in frames if frame.pcm)
            assert spoken == "Bon dia !  Tot bé ."
        finally:
            session.close()
            await asyncio.wait_for(worker, 2)

    asyncio.run(run())


def test_pipeline_reports_response_with_only_emoticons():
    async def run():
        class Model:
            async def stream(self, messages):
                yield "\N{SMILING FACE WITH SMILING EYES} :)"

        session = VoiceSession()
        worker = asyncio.create_task(
            pipeline.VoicePipeline(Recognizer(), Model(), Synthesizer()).run(session)
        )
        try:
            send_utterance(session)
            frame = await asyncio.wait_for(session.next_output(), 2)
            assert frame.control["type"] == "interaction.error"
            assert frame.control["code"] == "tts_error"
        finally:
            session.close()
            await asyncio.wait_for(worker, 2)

    asyncio.run(run())


def test_fragmented_audio_reaches_catalan_stt_only_after_input_end(monkeypatch, tmp_path):
    async def run():
        calls = []

        class Whisper:
            def __init__(self, path, **kwargs):
                pass

            def transcribe(self, samples, **kwargs):
                calls.append((len(samples), kwargs))
                return iter([SimpleNamespace(text=" bon dia ")]), None

        class Model:
            async def stream(self, messages):
                assert messages[-1]["content"] == "bon dia"
                yield "Hola."

        model_dir = tmp_path / "whisper"
        model_dir.mkdir()
        for name in ("model.bin", "config.json", "tokenizer.json"):
            (model_dir / name).touch()
        monkeypatch.setattr(stt, "WhisperModel", Whisper)
        recognition = stt.CatalanSpeechRecognition(model_dir)
        session = VoiceSession()
        worker = asyncio.create_task(
            pipeline.VoicePipeline(recognition, Model(), Synthesizer()).run(session)
        )
        try:
            def message(kind, **fields):
                return json.dumps({"version": 1, "type": kind, "interaction_id": FIRST, **fields})

            session.receive_text(message("interaction.start"))
            for sequence in range(2):
                session.receive_text(message(
                    "audio.chunk", stream="input", sequence=sequence, byte_length=2
                ))
                session.receive_binary(b"\0\0")
            await asyncio.sleep(0.02)
            assert calls == []
            session.receive_text(message("input.end"))
            for _ in range(3):
                await asyncio.wait_for(session.next_output(), 2)
            assert calls[0][0] == 2 and calls[0][1]["language"] == "ca"
        finally:
            session.close()
            await asyncio.wait_for(worker, 2)

    asyncio.run(run())


@pytest.mark.parametrize("log_conversation", [False, True])
def test_pipeline_logs_correlated_phase_durations_without_content_by_default(
    caplog, log_conversation
):
    async def run():
        class PrivateRecognizer:
            def transcribe(self, pcm):
                assert pcm == b"\0\0"
                return "frase secreta de prova"

        class Model:
            async def stream(self, messages):
                assert messages[-1]["content"] == "frase secreta de prova"
                yield "resposta privada de prova. "
                yield "Segona frase.\n"

        session = VoiceSession()
        worker = asyncio.create_task(
            pipeline.VoicePipeline(
                PrivateRecognizer(), Model(), Synthesizer(),
                log_conversation=log_conversation,
            ).run(session)
        )
        caplog.set_level(logging.INFO)
        try:
            send_utterance(session)
            for _ in range(4):
                await asyncio.wait_for(session.next_output(), 2)
        finally:
            session.close()
            await asyncio.wait_for(worker, 2)

    asyncio.run(run())

    for phase in (
        "Voice input receive",
        "Voice recognition",
        "Voice model first fragment",
        "Voice first synthesizable segment",
        "Voice Piper first PCM",
    ):
        assert f"{phase} interaction_id={FIRST} duration=" in caplog.text
    assert f"Voice recognition interaction_id={FIRST} duration=" in caplog.text
    assert " audio_duration=0.000" in caplog.text
    if log_conversation:
        assert f"Voice input interaction_id={FIRST} text='frase secreta de prova'" in caplog.text
        assert f"Voice output interaction_id={FIRST} text='resposta privada de prova. '" in caplog.text
        assert f"Voice output interaction_id={FIRST} text='Segona frase.\\n'" in caplog.text
    else:
        assert "frase secreta de prova" not in caplog.text
        assert "resposta privada de prova" not in caplog.text
        assert "Segona frase" not in caplog.text
    assert r"\x00" not in caplog.text


def test_each_interaction_has_only_its_current_transcript():
    async def run():
        prompts = []

        class Model:
            async def stream(self, messages):
                prompts.append(messages)
                yield "Hola."

        session = VoiceSession()
        worker = asyncio.create_task(
            pipeline.VoicePipeline(Recognizer(), Model(), Synthesizer()).run(session)
        )
        try:
            for identifier in (FIRST, SECOND):
                send_utterance(session, identifier)
                for _ in range(3):
                    await asyncio.wait_for(session.next_output(), 2)
            assert prompts == [[
                {"role": "system", "content": pipeline._SYSTEM},
                {"role": "user", "content": "Bon dia"},
            ]] * 2
        finally:
            session.close()
            await asyncio.wait_for(worker, 2)

    asyncio.run(run())


@pytest.mark.parametrize(
    ("failure", "code"),
    [("stt", "stt_error"), ("model", "model_error"), ("tts", "tts_error")],
)
def test_pipeline_reports_failure_without_logging_content(failure, code, caplog):
    async def run():
        class RecognizerWithFailure:
            def transcribe(self, pcm):
                if failure == "stt":
                    raise stt.SpeechRecognitionError("private")
                return "pregunta privada"

        class Model:
            async def stream(self, messages):
                if failure == "model":
                    raise ollama.OllamaError("private")
                yield "resposta privada."

        class SynthesizerWithFailure:
            def synthesize(self, text):
                raise tts.SpeechSynthesisError("private")
                yield

        session = VoiceSession()
        worker = asyncio.create_task(pipeline.VoicePipeline(
            RecognizerWithFailure(), Model(), SynthesizerWithFailure()
        ).run(session))
        try:
            send_utterance(session)
            frame = await asyncio.wait_for(session.next_output(), 2)
            assert frame.control["type"] == "interaction.error"
            assert frame.control["code"] == code
            assert "privada" not in caplog.text
        finally:
            session.close()
            await asyncio.wait_for(worker, 2)

    asyncio.run(run())


def test_cancelled_slow_recognition_cannot_emit_old_response():
    async def run():
        entered = threading.Event()
        release = threading.Event()

        class SlowRecognizer:
            calls = 0

            def transcribe(self, pcm):
                self.calls += 1
                if self.calls == 1:
                    entered.set()
                    assert release.wait(2)
                    return "obsolete"
                return "new"

        class Model:
            async def stream(self, messages):
                assert messages[-1]["content"] == "new"
                yield "Nova resposta."

        session = VoiceSession()
        worker = asyncio.create_task(
            pipeline.VoicePipeline(SlowRecognizer(), Model(), Synthesizer()).run(session)
        )
        try:
            send_utterance(session)
            assert await asyncio.to_thread(entered.wait, 2)
            session.receive_text(json.dumps({
                "version": 1, "type": "interaction.cancel", "interaction_id": FIRST,
            }))
            send_utterance(session, SECOND)
            release.set()
            frames = [await asyncio.wait_for(session.next_output(), 2) for _ in range(3)]
            assert all(frame.control["interaction_id"] == SECOND for frame in frames)
            assert frames[-1].control["type"] == "response.end"
        finally:
            release.set()
            session.close()
            await asyncio.wait_for(worker, 2)

    asyncio.run(run())


@pytest.mark.parametrize("stage", ["model", "tts"])
def test_cancelled_generation_or_synthesis_cannot_leak_late_audio(stage):
    async def run():
        entered = threading.Event()
        release = threading.Event()
        model_cancelled = asyncio.Event()

        class Model:
            async def stream(self, messages):
                if messages[-1]["content"] == "first" and stage == "model":
                    try:
                        entered.set()
                        await asyncio.Event().wait()
                    finally:
                        model_cancelled.set()
                yield "Resposta."

        class RecognizerWithDifferentText:
            calls = 0

            def transcribe(self, pcm):
                self.calls += 1
                return "first" if self.calls == 1 else "second"

        class SlowSynthesis:
            calls = 0

            def synthesize(self, text):
                self.calls += 1
                if self.calls == 1 and stage == "tts":
                    entered.set()
                    assert release.wait(2)
                    yield tts.SpeechChunk(22050, b"\x01\x00")
                else:
                    yield tts.SpeechChunk(22050, b"\x02\x00")

        session = VoiceSession()
        worker = asyncio.create_task(pipeline.VoicePipeline(
            RecognizerWithDifferentText(), Model(), SlowSynthesis()
        ).run(session))
        try:
            send_utterance(session)
            assert await asyncio.to_thread(entered.wait, 2)
            session.receive_text(json.dumps({
                "version": 1, "type": "interaction.cancel", "interaction_id": FIRST,
            }))
            send_utterance(session, SECOND)
            if stage == "model":
                await asyncio.wait_for(model_cancelled.wait(), 2)
            release.set()
            frames = [await asyncio.wait_for(session.next_output(), 2) for _ in range(3)]
            assert all(frame.control["interaction_id"] == SECOND for frame in frames)
            assert frames[1].pcm == b"\x02\x00"
            assert frames[-1].control["type"] == "response.end"
        finally:
            release.set()
            session.close()
            await asyncio.wait_for(worker, 2)

    asyncio.run(run())


def test_pipeline_logs_ollama_stats_without_private_text(caplog):
    async def run():
        def respond(request):
            body = (
                b'{"message":{"content":"Resposta secreta."},"done":true,'
                b'"load_duration":10000000,"prompt_eval_count":15,'
                b'"prompt_eval_duration":25000000,"eval_count":3,'
                b'"eval_duration":45000000,"total_duration":80000000,'
                b'"done_reason":"length"}\n'
            )
            return httpx.Response(200, content=body)

        model = ollama.LocalOllama(transport=httpx.MockTransport(respond))
        session = VoiceSession()
        worker = asyncio.create_task(
            pipeline.VoicePipeline(Recognizer(), model, Synthesizer()).run(session)
        )
        caplog.set_level(logging.INFO)
        try:
            send_utterance(session)
            for _ in range(3):
                await asyncio.wait_for(session.next_output(), 2)
        finally:
            session.close()
            await asyncio.wait_for(worker, 2)

    asyncio.run(run())
    assert f"Voice model stats interaction_id={FIRST} " in caplog.text
    assert "load_duration_ms=10.0" in caplog.text
    assert "prompt_eval_duration_ms=25.0" in caplog.text
    assert "eval_duration_ms=45.0" in caplog.text
    assert "total_duration_ms=80.0" in caplog.text
    assert "prompt_eval_count=15" in caplog.text
    assert "eval_count=3" in caplog.text
    assert "done_reason=length" in caplog.text
    assert "Resposta secreta" not in caplog.text
    assert "Bon dia" not in caplog.text
