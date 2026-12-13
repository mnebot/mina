import sys
from pathlib import Path
from types import ModuleType
from typing import Optional

import pytest

from mina.voice import VoiceAdapterError
from mina.wakeword import OpenWakeWordDetector


class FakeNumpy:
    int16 = object()

    @staticmethod
    def frombuffer(audio: bytes, *, dtype: object) -> tuple[bytes, object]:
        return audio, dtype


class FakeModel:
    def __init__(self, *, scores: Optional[dict[str, float]] = None) -> None:
        self.scores = scores or {}
        self.received_audio: Optional[tuple[bytes, object]] = None
        self.predict_options: Optional[dict[str, object]] = None

    def predict(
        self,
        audio: tuple[bytes, object],
        *,
        debounce_time: float,
        threshold: dict[str, float],
    ) -> dict[str, float]:
        self.received_audio = audio
        self.predict_options = {
            "debounce_time": debounce_time,
            "threshold": threshold,
        }
        return self.scores


class FakeLibraryFailure(Exception):
    pass


def install_fake_wakeword_dependencies(
    monkeypatch: pytest.MonkeyPatch,
    model: FakeModel,
    *,
    load_failure: Optional[Exception] = None,
) -> None:
    numpy = ModuleType("numpy")
    numpy.int16 = FakeNumpy.int16  # type: ignore[attr-defined]
    numpy.frombuffer = FakeNumpy.frombuffer  # type: ignore[attr-defined]

    wakeword = ModuleType("openwakeword")
    wakeword.__path__ = []  # type: ignore[attr-defined]
    model_module = ModuleType("openwakeword.model")

    def create_model(**_: object) -> FakeModel:
        if load_failure is not None:
            raise load_failure
        return model

    model_module.Model = create_model  # type: ignore[attr-defined]

    monkeypatch.setitem(sys.modules, "numpy", numpy)
    monkeypatch.setitem(sys.modules, "openwakeword", wakeword)
    monkeypatch.setitem(sys.modules, "openwakeword.model", model_module)


def test_openwakeword_detector_uses_configured_mina_model(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    model_path = tmp_path / "mina_custom.onnx"
    model_path.touch()
    model = FakeModel(scores={"mina_custom": 0.8})
    install_fake_wakeword_dependencies(monkeypatch, model)

    detector = OpenWakeWordDetector(model_path, threshold=0.7)

    assert detector.is_detected(b"wake-word-audio") is True
    assert model.received_audio == (b"wake-word-audio", FakeNumpy.int16)
    assert model.predict_options == {
        "debounce_time": 1.0,
        "threshold": {"mina_custom": 0.7},
    }


def test_openwakeword_detector_requires_explicit_local_model(tmp_path: Path) -> None:
    with pytest.raises(VoiceAdapterError, match="model for 'mina' is missing"):
        OpenWakeWordDetector(tmp_path / "missing.onnx")


def test_openwakeword_detector_rejects_invalid_threshold(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="threshold"):
        OpenWakeWordDetector(tmp_path / "mina.onnx", threshold=0)


def test_openwakeword_detector_reports_library_model_load_failures(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    model_path = tmp_path / "mina.onnx"
    model_path.touch()
    install_fake_wakeword_dependencies(
        monkeypatch,
        FakeModel(),
        load_failure=FakeLibraryFailure("runtime model loading failed"),
    )

    with pytest.raises(VoiceAdapterError, match="Unable to load.*mina"):
        OpenWakeWordDetector(model_path)


def test_openwakeword_detector_reports_library_inference_failures(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    model_path = tmp_path / "mina.onnx"
    model_path.touch()

    class FailingModel(FakeModel):
        def predict(
            self,
            audio: tuple[bytes, object],
            *,
            debounce_time: float,
            threshold: dict[str, float],
        ) -> dict[str, float]:
            del audio, debounce_time, threshold
            raise FakeLibraryFailure("runtime prediction failed")

    install_fake_wakeword_dependencies(monkeypatch, FailingModel())
    detector = OpenWakeWordDetector(model_path)

    with pytest.raises(VoiceAdapterError, match="Local wake-word detection failed"):
        detector.is_detected(b"wake-word-audio")
