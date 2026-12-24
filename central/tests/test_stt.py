import asyncio
import json
from types import SimpleNamespace

import numpy
import pytest

from mina_central import stt
from mina_central.session import MAX_INPUT_BYTES, VoiceSession


ID = "550e8400-e29b-41d4-a716-446655440000"


@pytest.fixture
def model_files(tmp_path):
    for name in ("model.bin", "config.json", "tokenizer.json"):
        (tmp_path / name).touch()
    return tmp_path


def test_fragmented_utterance_is_transcribed_locally_in_catalan(monkeypatch, model_files) -> None:
    observed = {}

    class Model:
        def __init__(self, path, **kwargs):
            observed["model"] = (path, kwargs)

        def transcribe(self, samples, **kwargs):
            observed["samples"] = samples.copy()
            observed["options"] = kwargs
            return iter([SimpleNamespace(text=" bon "), SimpleNamespace(text=" dia")]), None

    monkeypatch.setattr(stt, "WhisperModel", Model)
    recognizer = stt.CatalanSpeechRecognition(model_files)
    session = VoiceSession()

    def message(kind, **fields):
        return json.dumps({"version": 1, "type": kind, "interaction_id": ID, **fields})

    session.receive_text(message("interaction.start"))
    for sequence, pcm in enumerate((b"\0\0", b"\0\x40")):
        session.receive_text(message("audio.chunk", stream="input", sequence=sequence, byte_length=2))
        session.receive_binary(pcm)
    session.receive_text(message("input.end"))
    utterance = asyncio.run(session.next_utterance())
    assert recognizer.transcribe(utterance.pcm) == "bon dia"
    assert observed["model"][1]["local_files_only"] is True
    assert observed["options"]["language"] == "ca"
    numpy.testing.assert_array_equal(observed["samples"], numpy.array([0.0, 0.5], dtype=numpy.float32))
    session.close()


@pytest.mark.parametrize("pcm", [b"", b"\0", b"\0" * (MAX_INPUT_BYTES + 2)])
def test_invalid_audio_is_rejected_without_inference(monkeypatch, model_files, pcm) -> None:
    class Model:
        def __init__(self, *args, **kwargs):
            pass

        def transcribe(self, *args, **kwargs):
            pytest.fail("Invalid audio reached inference")

    monkeypatch.setattr(stt, "WhisperModel", Model)
    recognizer = stt.CatalanSpeechRecognition(model_files)
    with pytest.raises(stt.SpeechRecognitionError, match="Invalid PCM"):
        recognizer.transcribe(pcm)


@pytest.mark.parametrize("failure", ["empty", "lazy"])
def test_empty_and_lazy_inference_errors_are_sanitized(monkeypatch, model_files, failure) -> None:
    class Model:
        def __init__(self, *args, **kwargs):
            pass

        def transcribe(self, *args, **kwargs):
            def segments():
                if failure == "lazy":
                    raise RuntimeError("private transcript")
                yield SimpleNamespace(text=" ")

            return segments(), None

    monkeypatch.setattr(stt, "WhisperModel", Model)
    recognizer = stt.CatalanSpeechRecognition(model_files)
    with pytest.raises(stt.SpeechRecognitionError) as error:
        recognizer.transcribe(b"\0\0")
    assert "private transcript" not in str(error.value)


def test_incomplete_local_model_is_not_downloaded(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(stt, "WhisperModel", lambda *args, **kwargs: pytest.fail("Model loaded"))
    with pytest.raises(stt.SpeechRecognitionError, match="incomplete"):
        stt.CatalanSpeechRecognition(tmp_path)
