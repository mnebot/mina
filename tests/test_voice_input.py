from pathlib import Path
from typing import Optional

import pytest

from mina.audio import AudioDeviceError
import mina.voice_input as voice_input_module
from mina.voice import VoiceAdapterError


def test_voice_input_requires_local_wake_word_model(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.delenv("MINA_WAKE_WORD_MODEL_PATH", raising=False)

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
        def __init__(self, model_id: str, *, cache_dir: Optional[Path]) -> None:
            calls["whisper"] = (model_id, cache_dir)

    class FakeAudio:
        def __init__(self, backend: object, *, device_name: str, vad: object) -> None:
            calls["audio"] = (backend, device_name, vad)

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
            *,
            language: str,
            silence_duration_seconds: int,
        ) -> None:
            calls["runtime"] = (
                audio,
                wake_word,
                speech_recognition,
                text_input,
            )
            calls["options"] = (language, silence_duration_seconds)

        def process_once(self) -> bool:
            raise KeyboardInterrupt

        def close(self) -> None:
            calls["closed"] = True

    monkeypatch.setattr(voice_input_module, "AlsaAudioDeviceBackend", lambda: "alsa")
    monkeypatch.setattr(voice_input_module, "WebRtcVoiceActivityDetector", lambda: "vad")
    monkeypatch.setattr(voice_input_module, "JabraAudioCapture", FakeAudio)
    monkeypatch.setattr(voice_input_module, "OpenWakeWordDetector", FakeWakeWord)
    monkeypatch.setattr(
        voice_input_module,
        "FasterWhisperSpeechRecognition",
        FakeSpeechRecognition,
    )
    monkeypatch.setattr(voice_input_module, "MinaServiceTextInput", FakeTextInput)
    monkeypatch.setattr(voice_input_module, "VoiceTranscriptionRuntime", FakeRuntime)

    model_path = tmp_path / "mina.onnx"
    whisper_cache = tmp_path / "whisper-cache"
    socket_path = tmp_path / "mina.sock"
    monkeypatch.setenv("MINA_AUDIO_DEVICE_NAME", "Jabra SPEAK 510")
    monkeypatch.setenv("MINA_WAKE_WORD_MODEL_PATH", str(model_path))
    monkeypatch.setenv("MINA_WHISPER_MODEL_ID", "Systran/faster-whisper-tiny")
    monkeypatch.setenv("MINA_WHISPER_MODEL_CACHE", str(whisper_cache))
    monkeypatch.setenv("MINA_SOCKET_PATH", str(socket_path))

    result = voice_input_module.main([])

    assert result == 0
    assert calls["model_path"] == model_path
    assert calls["whisper"] == (
        "Systran/faster-whisper-tiny",
        whisper_cache,
    )
    assert calls["audio"] == ("alsa", "Jabra SPEAK 510", "vad")
    assert calls["options"] == ("auto", 3)
    assert calls["socket_path"] == socket_path
    assert calls["closed"] is True


@pytest.mark.parametrize(
    "failure",
    [
        AudioDeviceError("ALSA input failed"),
        VoiceAdapterError("wake-word inference failed"),
        VoiceAdapterError("local Whisper inference failed"),
        VoiceAdapterError("Mina delivery failed"),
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
    monkeypatch.setattr(voice_input_module, "WebRtcVoiceActivityDetector", fake_component)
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
        voice_input_module,
        "FasterWhisperSpeechRecognition",
        fake_component,
    )

    result = voice_input_module.main(
        [
            "--wake-word-model",
            "mina.onnx",
        ]
    )

    assert result == 1
    assert "Mina voice input failed" in caplog.text
    assert str(failure) in caplog.text


@pytest.mark.parametrize(
    ("component", "failure"),
    [
        ("JabraAudioCapture", AudioDeviceError("ALSA device unavailable")),
        ("OpenWakeWordDetector", VoiceAdapterError("wake-word model unavailable")),
        (
            "FasterWhisperSpeechRecognition",
            VoiceAdapterError("local Whisper model unavailable"),
        ),
    ],
)
def test_voice_input_logs_startup_adapter_failures(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    component: str,
    failure: Exception,
) -> None:
    def fake_component(*args: object, **kwargs: object) -> object:
        del args, kwargs
        return object()

    def fail_to_start(*args: object, **kwargs: object) -> object:
        del args, kwargs
        raise failure

    monkeypatch.setattr(voice_input_module, "AlsaAudioDeviceBackend", lambda: object())
    monkeypatch.setattr(voice_input_module, "WebRtcVoiceActivityDetector", fake_component)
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
    monkeypatch.setattr(
        voice_input_module,
        "FasterWhisperSpeechRecognition",
        fake_component,
    )
    monkeypatch.setattr(voice_input_module, component, fail_to_start)

    result = voice_input_module.main(["--wake-word-model", "mina.onnx"])

    assert result == 1
    assert "Unable to start Mina voice input" in caplog.text
    assert str(failure) in caplog.text
