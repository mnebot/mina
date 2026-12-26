from pathlib import Path

import pytest

from mina import voice_input
from mina.audio import AudioDeviceError
from mina.secure_transport import SecureTransportError
from mina.voice_client import SatelliteVoiceError


ARGS = [
    "--wake-word-model", "mina.onnx",
    "--central-host", "central.tailnet",
    "--central-port", "8765",
    "--central-device-id", "central-id",
]


def test_voice_input_requires_model_and_authorized_central(monkeypatch, capsys):
    for name in (
        "MINA_WAKE_WORD_MODEL_PATH", "MINA_CENTRAL_HOST",
        "MINA_CENTRAL_PORT", "MINA_CENTRAL_DEVICE_ID",
    ):
        monkeypatch.delenv(name, raising=False)
    with pytest.raises(SystemExit) as error:
        voice_input.main([])
    assert error.value.code == 2
    assert "MINA_WAKE_WORD_MODEL_PATH" in capsys.readouterr().err
    with pytest.raises(SystemExit) as error:
        voice_input.main(["--wake-word-model", "mina.onnx"])
    assert error.value.code == 2
    assert "MINA_CENTRAL_HOST" in capsys.readouterr().err


@pytest.mark.parametrize(
    "silence_env,silence_args,expected_silence",
    [(None, [], 1), ("2", [], 2), ("2", ["--silence-seconds", "4"], 4)],
)
def test_voice_input_uses_secure_central_and_closes_capture(
    monkeypatch, tmp_path, silence_env, silence_args, expected_silence
):
    calls = {}

    class Audio:
        def __init__(self, backend, *, device_name, vad):
            calls["audio"] = (backend, device_name, vad)

        def close(self):
            calls["closed"] = True

    class Capture:
        def __init__(self, wake, vad, *, silence_seconds):
            calls["capture"] = (wake, vad, silence_seconds)

    class Client:
        def __init__(self, audio, capture, player):
            calls["client"] = (audio, capture, player)

        async def run(self, websocket):
            raise SatelliteVoiceError("private message")

    class Transport:
        def __init__(self, host, port, device_id):
            calls["transport"] = (host, port, device_id)

        async def run(self, handler):
            with pytest.raises(SecureTransportError) as error:
                await handler("connection")
            assert "private" not in str(error.value)

    monkeypatch.setattr(voice_input, "OpenWakeWordDetector", lambda model: ("wake", model))
    monkeypatch.setattr(voice_input, "WebRtcVoiceActivityDetector", lambda: "vad")
    monkeypatch.setattr(voice_input, "AlsaAudioDeviceBackend", lambda: "alsa")
    monkeypatch.setattr(voice_input, "JabraAudioCapture", Audio)
    monkeypatch.setattr(voice_input, "JabraAudioPlayback", lambda **kwargs: "player")
    monkeypatch.setattr(voice_input, "PostWakeCapture", Capture)
    monkeypatch.setattr(voice_input, "SatelliteVoiceClient", Client)
    monkeypatch.setattr(voice_input, "SecureVoiceTransport", Transport)
    model = tmp_path / "mina.onnx"
    monkeypatch.setenv("MINA_WAKE_WORD_MODEL_PATH", str(model))
    monkeypatch.setenv("MINA_CENTRAL_HOST", "central.tailnet")
    monkeypatch.setenv("MINA_CENTRAL_PORT", "8765")
    monkeypatch.setenv("MINA_CENTRAL_DEVICE_ID", "central-id")
    if silence_env is None:
        monkeypatch.delenv("MINA_SILENCE_SECONDS", raising=False)
    else:
        monkeypatch.setenv("MINA_SILENCE_SECONDS", silence_env)
    assert voice_input.main(silence_args) == 0
    assert calls["transport"] == ("central.tailnet", 8765, "central-id")
    assert calls["audio"] == ("alsa", "Jabra SPEAK 510", "vad")
    assert calls["capture"] == (("wake", model), "vad", expected_silence)
    assert calls["closed"]
    assert not hasattr(voice_input, "FasterWhisperSpeechRecognition")
    assert not hasattr(voice_input, "MinaServiceTextInput")


def test_voice_input_uses_lan_transport_only_when_explicit(monkeypatch, tmp_path, caplog):
    caplog.set_level("INFO", logger="mina.voice_input")
    calls = {}

    class Audio:
        def __init__(self, *args, **kwargs):
            pass

        def close(self):
            calls["closed"] = True

    class Capture:
        def __init__(self, *args, **kwargs):
            pass

    class Client:
        def __init__(self, *args, **kwargs):
            pass

        async def run(self, websocket):
            pass

    class LanTransport:
        def __init__(self, host, port):
            calls["endpoint"] = (host, port)

        async def run(self, handler):
            calls["ran"] = True

    monkeypatch.setattr(voice_input, "OpenWakeWordDetector", lambda model: object())
    monkeypatch.setattr(voice_input, "WebRtcVoiceActivityDetector", lambda: object())
    monkeypatch.setattr(voice_input, "AlsaAudioDeviceBackend", lambda: object())
    monkeypatch.setattr(voice_input, "JabraAudioCapture", Audio)
    monkeypatch.setattr(voice_input, "JabraAudioPlayback", lambda **kwargs: object())
    monkeypatch.setattr(voice_input, "PostWakeCapture", Capture)
    monkeypatch.setattr(voice_input, "SatelliteVoiceClient", Client)
    monkeypatch.setattr(voice_input, "LanBenchmarkVoiceTransport", LanTransport)
    monkeypatch.setattr(
        voice_input, "SecureVoiceTransport",
        lambda *args: pytest.fail("Secure mode should not be selected"),
    )
    monkeypatch.setenv("MINA_WAKE_WORD_MODEL_PATH", str(tmp_path / "mina.onnx"))
    monkeypatch.setenv("MINA_CENTRAL_HOST", "192.168.1.20")
    monkeypatch.setenv("MINA_CENTRAL_PORT", "8765")
    monkeypatch.delenv("MINA_CENTRAL_DEVICE_ID", raising=False)

    assert voice_input.main(["--transport-mode", "lan-benchmark"]) == 0
    assert calls == {"endpoint": ("192.168.1.20", 8765), "ran": True, "closed": True}
    assert "waiting for the LAN benchmark central" in caplog.text


def test_voice_input_surfaces_audio_startup_failure(monkeypatch, caplog):
    def fail(*args, **kwargs):
        raise AudioDeviceError("ALSA device unavailable")

    monkeypatch.setattr(voice_input, "OpenWakeWordDetector", lambda path: object())
    monkeypatch.setattr(voice_input, "WebRtcVoiceActivityDetector", lambda: object())
    monkeypatch.setattr(voice_input, "JabraAudioPlayback", fail)
    assert voice_input.main(ARGS) == 1
    assert "ALSA device unavailable" in caplog.text
