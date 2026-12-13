import struct
import sys
from pathlib import Path
from types import ModuleType
from typing import Optional

import pytest

from mina.voice import VoiceAdapterError
from mina.whisper import DEFAULT_WHISPER_MODEL_ID, OnnxWhisperSpeechRecognition


FLOAT32 = object()


class FakeSamples:
    def __init__(self, values: list[int] | list[float]) -> None:
        self.values = values

    def astype(self, dtype: object) -> FakeSamples:
        assert dtype is FLOAT32
        return FakeSamples([float(value) for value in self.values])

    def __itruediv__(self, divisor: float) -> FakeSamples:
        self.values = [value / divisor for value in self.values]
        return self

    def tolist(self) -> list[int] | list[float]:
        return self.values


class FakeNumpy(ModuleType):
    def __init__(self) -> None:
        super().__init__("numpy")
        self.float32 = FLOAT32

    def frombuffer(self, audio: bytes, *, dtype: str) -> FakeSamples:
        assert dtype == "<i2"
        sample_count = len(audio) // 2
        return FakeSamples(list(struct.unpack(f"<{sample_count}h", audio)))


class FakeProcessor:
    def __init__(self) -> None:
        self.audio: Optional[FakeSamples] = None
        self.sampling_rate: Optional[int] = None
        self.return_tensors: Optional[str] = None
        self.decoded_ids: object = None
        self.skip_special_tokens: Optional[bool] = None

    def __call__(
        self,
        audio: object,
        *,
        sampling_rate: int,
        return_tensors: str,
    ) -> dict[str, object]:
        assert isinstance(audio, FakeSamples)
        self.audio = audio
        self.sampling_rate = sampling_rate
        self.return_tensors = return_tensors
        return {"input_features": "whisper-features"}

    def batch_decode(
        self,
        predicted_ids: object,
        *,
        skip_special_tokens: bool,
    ) -> list[str]:
        self.decoded_ids = predicted_ids
        self.skip_special_tokens = skip_special_tokens
        return ["  encén el llum  "]


class FakeLibraryFailure(Exception):
    pass


class FakeModel:
    def __init__(self) -> None:
        self.input_features: object = None
        self.language: Optional[str] = None
        self.task: Optional[str] = None
        self.failure: Optional[Exception] = None

    def generate(
        self,
        *,
        input_features: object,
        language: str,
        task: str,
    ) -> list[list[int]]:
        if self.failure is not None:
            raise self.failure
        self.input_features = input_features
        self.language = language
        self.task = task
        return [[1, 2, 3]]


def install_fake_whisper_dependencies(
    monkeypatch: pytest.MonkeyPatch,
    processor: FakeProcessor,
    model: FakeModel,
    *,
    load_failure: Optional[Exception] = None,
) -> dict[str, object]:
    calls: dict[str, object] = {}

    class FakeAutoConfig:
        @staticmethod
        def from_pretrained(model_id: str, **options: object) -> str:
            calls["config"] = (model_id, options)
            if load_failure is not None:
                raise load_failure
            return "whisper-config"

    class FakeAutoProcessor:
        @staticmethod
        def from_pretrained(model_id: str, **options: object) -> FakeProcessor:
            calls["processor"] = (model_id, options)
            return processor

    class FakeOrtModel:
        @staticmethod
        def from_pretrained(
            model_id: str,
            **options: object,
        ) -> FakeModel:
            calls["model"] = (model_id, options)
            return model

    transformers = ModuleType("transformers")
    transformers.AutoConfig = FakeAutoConfig  # type: ignore[attr-defined]
    transformers.AutoProcessor = FakeAutoProcessor  # type: ignore[attr-defined]

    optimum = ModuleType("optimum")
    optimum.__path__ = []  # type: ignore[attr-defined]
    onnxruntime = ModuleType("optimum.onnxruntime")
    onnxruntime.ORTModelForSpeechSeq2Seq = FakeOrtModel  # type: ignore[attr-defined]

    monkeypatch.setitem(sys.modules, "transformers", transformers)
    monkeypatch.setitem(sys.modules, "optimum", optimum)
    monkeypatch.setitem(sys.modules, "optimum.onnxruntime", onnxruntime)
    monkeypatch.setitem(sys.modules, "numpy", FakeNumpy())
    return calls


def test_whisper_transcribes_pcm_and_forces_catalan(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    processor = FakeProcessor()
    model = FakeModel()
    calls = install_fake_whisper_dependencies(monkeypatch, processor, model)

    recognizer = OnnxWhisperSpeechRecognition(cache_dir=tmp_path)
    transcript = recognizer.transcribe(b"\x00\x80\x00\x40", language="es")

    assert transcript == "encén el llum"
    assert processor.audio is not None
    assert processor.audio.tolist() == [-1.0, 0.5]
    assert processor.sampling_rate == 16000
    assert processor.return_tensors == "pt"
    assert model.input_features == "whisper-features"
    assert model.language == "ca"
    assert model.task == "transcribe"
    assert processor.decoded_ids == [[1, 2, 3]]
    assert processor.skip_special_tokens is True
    assert calls["config"] == (
        DEFAULT_WHISPER_MODEL_ID,
        {"local_files_only": True, "cache_dir": str(tmp_path)},
    )
    model_options = calls["model"][1]  # type: ignore[index]
    assert model_options["provider"] == "CPUExecutionProvider"
    assert model_options["subfolder"] == "onnx"
    assert model_options["encoder_file_name"] == "encoder_model_int8.onnx"
    assert model_options["decoder_file_name"] == "decoder_model_int8.onnx"
    assert (
        model_options["decoder_with_past_file_name"]
        == "decoder_with_past_model_int8.onnx"
    )
    assert model_options["use_merged"] is False


def test_whisper_reports_model_loading_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = install_fake_whisper_dependencies(
        monkeypatch,
        FakeProcessor(),
        FakeModel(),
        load_failure=FakeLibraryFailure("model files unavailable"),
    )

    with pytest.raises(VoiceAdapterError, match="model files unavailable"):
        OnnxWhisperSpeechRecognition()

    assert "config" in calls


def test_whisper_reports_inference_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    processor = FakeProcessor()
    model = FakeModel()
    model.failure = FakeLibraryFailure("ONNX session failed")
    install_fake_whisper_dependencies(monkeypatch, processor, model)

    recognizer = OnnxWhisperSpeechRecognition()

    with pytest.raises(VoiceAdapterError, match="ONNX session failed"):
        recognizer.transcribe(b"\x00\x00", language="ca")


def test_whisper_rejects_empty_or_incomplete_pcm(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    install_fake_whisper_dependencies(
        monkeypatch,
        FakeProcessor(),
        FakeModel(),
    )
    recognizer = OnnxWhisperSpeechRecognition()

    with pytest.raises(VoiceAdapterError, match="empty utterance"):
        recognizer.transcribe(b"", language="ca")
    with pytest.raises(VoiceAdapterError, match="16-bit PCM"):
        recognizer.transcribe(b"\x00", language="ca")
