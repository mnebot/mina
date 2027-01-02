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
    assert observed["model"][1] == {
        "device": "cpu",
        "compute_type": "int8",
        "cpu_threads": 4,
        "num_workers": 1,
        "local_files_only": True,
    }
    assert observed["options"] == {
        "language": "ca",
        "beam_size": 1,
        "best_of": 1,
        "condition_on_previous_text": False,
        "without_timestamps": True,
        "vad_filter": False,
    }
    numpy.testing.assert_array_equal(observed["samples"], numpy.array([0.0, 0.5], dtype=numpy.float32))
    session.close()


def test_custom_decoding_options_and_vad_are_forwarded(monkeypatch, model_files) -> None:
    observed = {}

    class Model:
        def __init__(self, path, **kwargs):
            observed["model"] = kwargs

        def transcribe(self, samples, **kwargs):
            observed["options"] = kwargs
            return iter([SimpleNamespace(text="hola")]), None

    monkeypatch.setattr(stt, "WhisperModel", Model)
    recognizer = stt.CatalanSpeechRecognition(
        model_files,
        compute_type="int8_float32",
        cpu_threads=3,
        num_workers=2,
        beam_size=2,
        initial_prompt="Conversa en català.",
        vad_filter=True,
    )
    assert recognizer.transcribe(b"\0\0") == "hola"
    assert observed["model"]["compute_type"] == "int8_float32"
    assert observed["model"]["cpu_threads"] == 3
    assert observed["model"]["num_workers"] == 2
    assert observed["options"]["beam_size"] == 2
    assert observed["options"]["condition_on_previous_text"] is False
    assert observed["options"]["without_timestamps"] is True
    assert observed["options"]["initial_prompt"] == "Conversa en català."
    assert observed["options"]["vad_filter"] is True
    assert observed["options"]["vad_parameters"] == {
        "min_silence_duration_ms": 400,
        "speech_pad_ms": 150,
    }


@pytest.mark.parametrize(
    "kwargs",
    [
        {"cpu_threads": 0},
        {"cpu_threads": True},
        {"num_workers": 0},
        {"beam_size": 0},
        {"best_of": 0},
        {"compute_type": "  "},
    ],
)
def test_invalid_stt_settings_are_rejected(monkeypatch, model_files, kwargs) -> None:
    monkeypatch.setattr(stt, "WhisperModel", lambda *args, **kwargs: pytest.fail("Model loaded"))
    with pytest.raises(ValueError, match="Invalid local speech-recognition settings"):
        stt.CatalanSpeechRecognition(model_files, **kwargs)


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
