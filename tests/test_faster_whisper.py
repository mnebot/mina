import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from mina.voice import VoiceAdapterError
from mina.whisper import FasterWhisperSpeechRecognition


@pytest.mark.parametrize(("language", "expected_language"), [("auto", None), ("ca", "ca")])
def test_faster_whisper_loads_local_int8_model_and_transcribes(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, language: str, expected_language: str | None
) -> None:
    calls: dict[str, object] = {}

    class FakeModel:
        def __init__(self, model_id: str, **kwargs: object) -> None:
            calls["model"] = (model_id, kwargs)

        def transcribe(self, audio: object, **kwargs: object):
            calls["audio"] = audio
            calls["options"] = kwargs
            return iter([SimpleNamespace(text=" hola"), SimpleNamespace(text=" món ")]), None

    class FakeSamples:
        def astype(self, dtype: object):
            return self

        def __itruediv__(self, value: float):
            return self

    samples = FakeSamples()
    monkeypatch.setitem(
        sys.modules,
        "numpy",
        SimpleNamespace(frombuffer=lambda audio, dtype: samples, float32="float32"),
    )
    monkeypatch.setitem(sys.modules, "faster_whisper", SimpleNamespace(WhisperModel=FakeModel))
    recognizer = FasterWhisperSpeechRecognition("test/model", cache_dir=tmp_path)

    assert recognizer.transcribe(b"\x00\x00\x00\x40", language=language) == "hola món"
    assert calls["model"] == (
        "test/model",
        {
            "device": "cpu",
            "compute_type": "int8",
            "cpu_threads": 2,
            "download_root": str(tmp_path),
            "local_files_only": True,
        },
    )
    assert calls["audio"] is samples
    assert calls["options"] == {
        "language": expected_language, "beam_size": 1, "vad_filter": False
    }


def test_faster_whisper_reports_lazy_inference_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class FakeModel:
        def __init__(self, *args: object, **kwargs: object) -> None:
            pass

        def transcribe(self, *args: object, **kwargs: object):
            def segments():
                raise RuntimeError("decoder failed")
                yield

            return segments(), None

    class FakeSamples:
        def astype(self, dtype: object):
            return self

        def __itruediv__(self, value: float):
            return self

    monkeypatch.setitem(
        sys.modules,
        "numpy",
        SimpleNamespace(frombuffer=lambda audio, dtype: FakeSamples(), float32="float32"),
    )
    monkeypatch.setitem(sys.modules, "faster_whisper", SimpleNamespace(WhisperModel=FakeModel))
    recognizer = FasterWhisperSpeechRecognition()
    with pytest.raises(VoiceAdapterError, match="decoder failed"):
        recognizer.transcribe(b"\x00\x00", language="ca")
