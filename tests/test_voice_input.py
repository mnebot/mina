from pathlib import Path

import pytest

from mina.audio import AudioDeviceError
import mina.voice_input as voice_input_module
import mina.wyoming as wyoming_module
from mina.voice import VoiceAdapterError


def test_voice_input_requires_model_and_wyoming_host(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.delenv("MINA_WAKE_WORD_MODEL_PATH", raising=False)
    monkeypatch.delenv("MINA_WYOMING_HOST", raising=False)

    with pytest.raises(SystemExit) as error:
        voice_input_module.main([])

    assert error.value.code == 2
    assert "MINA_WAKE_WORD_MODEL_PATH" in capsys.readouterr().err


def test_voice_input_cli_uses_systemd_environment_and_stops_cleanly(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    calls: dict[str, object] = {}

    class FakeWakeWord:
        def __init__(self, model_path: Path) -> None:
            calls["model_path"] = model_path

    class FakeSpeechRecognition:
        def __init__(self, host: str, port: int) -> None:
            calls["wyoming"] = (host, port)

    class FakeAudio:
        def __init__(self, backend: object, *, device_name: str) -> None:
            calls["audio"] = (backend, device_name)

    class FakeTextInput:
        def __init__(self, socket_path: Path) -> None:
            calls["socket_path"] = socket_path

    class FakeRuntime:
        def __init__(
            self,
            audio: FakeAudio,
            wake_word: FakeWakeWord,
            speech_recognition: FakeSpeechRecognition,
            text_input: FakeTextInput,
        ) -> None:
            calls["runtime"] = (
                audio,
                wake_word,
                speech_recognition,
                text_input,
            )

        def process_once(self) -> bool:
            raise KeyboardInterrupt

        def close(self) -> None:
            calls["closed"] = True

    monkeypatch.setattr(voice_input_module, "AlsaAudioDeviceBackend", lambda: "alsa")
    monkeypatch.setattr(voice_input_module, "JabraAudioCapture", FakeAudio)
    monkeypatch.setattr(voice_input_module, "OpenWakeWordDetector", FakeWakeWord)
    monkeypatch.setattr(wyoming_module, "WyomingSpeechRecognition", FakeSpeechRecognition)
    monkeypatch.setattr(voice_input_module, "MinaServiceTextInput", FakeTextInput)
    monkeypatch.setattr(voice_input_module, "VoiceTranscriptionRuntime", FakeRuntime)

    model_path = tmp_path / "mina.onnx"
    socket_path = tmp_path / "mina.sock"
    monkeypatch.setenv("MINA_AUDIO_DEVICE_NAME", "Jabra SPEAK 510")
    monkeypatch.setenv("MINA_WAKE_WORD_MODEL_PATH", str(model_path))
    monkeypatch.setenv("MINA_WYOMING_HOST", "wyoming.local")
    monkeypatch.setenv("MINA_WYOMING_PORT", "10301")
    monkeypatch.setenv("MINA_SOCKET_PATH", str(socket_path))

    result = voice_input_module.main([])

    assert result == 0
    assert calls["model_path"] == model_path
    assert calls["wyoming"] == ("wyoming.local", 10301)
    assert calls["audio"] == ("alsa", "Jabra SPEAK 510")
    assert calls["socket_path"] == socket_path
    assert calls["closed"] is True


@pytest.mark.parametrize(
    "failure",
    [
        AudioDeviceError("ALSA input failed"),
        VoiceAdapterError("transcription delivery failed"),
    ],
)
def test_voice_input_logs_operational_failures(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    failure: Exception,
) -> None:
    def fake_component(*args: object, **kwargs: object) -> object:
        del args, kwargs
        return object()

    class FailingRuntime:
        def __init__(self, *args: object, **kwargs: object) -> None:
            del args, kwargs

        def process_once(self) -> bool:
            raise failure

        def close(self) -> None:
            pass

    monkeypatch.setattr(voice_input_module, "AlsaAudioDeviceBackend", lambda: object())
    monkeypatch.setattr(
        voice_input_module,
        "JabraAudioCapture",
        fake_component,
    )
    monkeypatch.setattr(
        voice_input_module,
        "OpenWakeWordDetector",
        fake_component,
    )
    monkeypatch.setattr(voice_input_module, "MinaServiceTextInput", fake_component)
    monkeypatch.setattr(voice_input_module, "VoiceTranscriptionRuntime", FailingRuntime)
    monkeypatch.setattr(
        wyoming_module,
        "WyomingSpeechRecognition",
        fake_component,
    )

    result = voice_input_module.main(
        [
            "--wake-word-model",
            "mina.onnx",
            "--wyoming-host",
            "wyoming.local",
        ]
    )

    assert result == 1
    assert "Mina voice input failed" in caplog.text
    assert str(failure) in caplog.text
