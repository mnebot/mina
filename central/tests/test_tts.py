import json
import logging
from pathlib import Path
from types import SimpleNamespace

import numpy
import pytest
import soxr

from mina_central import tts


@pytest.fixture
def model_file(tmp_path: Path) -> Path:
    model = tmp_path / "ona.onnx"
    model.touch()
    Path(str(model) + ".json").write_text(
        json.dumps({
            "phoneme_type": "espeak",
            "espeak": {"voice": "ca"},
            "audio": {"sample_rate": 22050},
        }),
        encoding="utf-8",
    )
    return model


@pytest.fixture(autouse=True)
def restore_piper_log_filters():
    yield
    for name in ("piper_tts.voice", "piper_tts.phoneme_ids"):
        logging.getLogger(name).removeFilter(tts._REDACT_PIPER_LOG)


def audio(pcm=b"\0\0", **overrides):
    values = {
        "sample_rate": 22050,
        "sample_width": 2,
        "sample_channels": 1,
        "audio_int16_bytes": pcm,
    }
    values.update(overrides)
    return SimpleNamespace(**values)


def test_synthesis_streams_bounded_pcm_without_logging_text(
    monkeypatch, model_file, caplog
) -> None:
    emitted = []

    class Voice:
        @staticmethod
        def load(model, config_path):
            assert model == model_file
            assert config_path == Path(str(model_file) + ".json")
            return Voice()

        def synthesize(self, text):
            logging.getLogger("piper_tts.voice").debug("text=%s", text)
            logging.getLogger("piper_tts.phoneme_ids").warning("phoneme=%s", text)
            yield audio(b"\x01\0" * 16001)
            emitted.append("second")
            yield audio(b"\x02\0")

    monkeypatch.setattr(tts, "PiperVoice", Voice)
    caplog.set_level(logging.DEBUG)
    synthesizer = tts.CatalanSpeechSynthesis(model_file)
    stream = synthesizer.synthesize("text privat")
    first = next(stream)
    assert emitted == []
    chunks = [first, *stream]
    assert chunks and all(0 < len(chunk.pcm) <= 32000 for chunk in chunks)
    assert all(chunk.sample_rate == 16000 for chunk in chunks)
    expected = soxr.resample(
        numpy.frombuffer(b"\x01\0" * 16001 + b"\x02\0", dtype="<i2"), 22050, 16000
    )
    numpy.testing.assert_allclose(
        numpy.frombuffer(b"".join(chunk.pcm for chunk in chunks), dtype="<i2"), expected,
        atol=2, rtol=0,
    )
    assert "text privat" not in caplog.text
    assert "Piper diagnostic; details omitted" in caplog.text


@pytest.mark.parametrize(
    "chunk",
    [
        audio(b""),
        audio(b"\0"),
        audio(sample_rate=16000),
        audio(sample_width=4),
        audio(sample_channels=2),
    ],
)
def test_invalid_audio_is_rejected(monkeypatch, model_file, chunk) -> None:
    monkeypatch.setattr(
        tts.PiperVoice, "load", lambda *args, **kwargs: SimpleNamespace(
            synthesize=lambda text: iter([chunk])
        )
    )
    synthesizer = tts.CatalanSpeechSynthesis(model_file)
    with pytest.raises(tts.SpeechSynthesisError, match="Piper returned"):
        list(synthesizer.synthesize("hola"))


@pytest.mark.parametrize("failure", ["empty_text", "no_audio", "inference"])
def test_empty_or_failed_synthesis_is_reported_without_private_details(
    monkeypatch, model_file, failure
) -> None:
    def generate(text):
        if failure == "inference":
            raise RuntimeError("private response")
        return iter([])

    monkeypatch.setattr(
        tts.PiperVoice, "load", lambda *args, **kwargs: SimpleNamespace(synthesize=generate)
    )
    synthesizer = tts.CatalanSpeechSynthesis(model_file)
    with pytest.raises(tts.SpeechSynthesisError) as error:
        list(synthesizer.synthesize("" if failure == "empty_text" else "hola"))
    assert "private response" not in str(error.value)


def test_non_catalan_model_is_rejected_before_loading(monkeypatch, model_file) -> None:
    Path(str(model_file) + ".json").write_text(
        '{"phoneme_type":"espeak","espeak":{"voice":"en"},"audio":{"sample_rate":22050}}',
        encoding="utf-8",
    )
    monkeypatch.setattr(tts.PiperVoice, "load", lambda *args, **kwargs: pytest.fail("Model loaded"))
    with pytest.raises(tts.SpeechSynthesisError, match="Catalan"):
        tts.CatalanSpeechSynthesis(model_file)
