import os
import asyncio
import re
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from mina import voice_input
from mina.audio import AudioDeviceError
from mina.secure_transport import SecureTransportError
from mina.voice_client import SatelliteVoiceError
from mina.voice_display_state import DisplayState, VoiceDisplayState


ARGS = [
    "--wake-word-model", "mina.onnx",
    "--central-host", "central.tailnet",
    "--central-port", "8765",
    "--central-device-id", "central-id",
]


@pytest.mark.parametrize(
    "script,expected",
    [
        (
            "from mina import voice_input\n"
            "def fail(_): raise voice_input.VoiceAdapterError('timestamp check')\n"
            "voice_input.OpenWakeWordDetector = fail\n"
            "voice_input.main(['--central-host', 'central', '--central-device-id', 'id'])\n",
            "ERROR Unable to start Mina voice input: timestamp check",
        ),
        (
            "import logging\n"
            "from mina import service\n"
            "service.serve = lambda *args, **kwargs: logging.getLogger('mina.test').info('timestamp check')\n"
            "service.main()\n",
            "INFO timestamp check",
        ),
    ],
)
def test_satellite_service_logs_include_local_timestamp_with_milliseconds(script, expected):
    env = os.environ.copy()
    env["PYTHONPATH"] = str(Path(__file__).resolve().parents[1] / "src")
    result = subprocess.run(
        [sys.executable, "-c", script],
        capture_output=True, text=True, check=True, env=env, timeout=30,
    )
    assert re.search(
        r"(?m)^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}\.\d{3} "
        + re.escape(expected) + r"$",
        result.stderr,
    )


def test_voice_input_requires_host_and_authorized_central_for_secure_mode(monkeypatch, capsys):
    for name in (
        "MINA_WAKE_WORD_MODEL_PATH", "MINA_CENTRAL_HOST",
        "MINA_CENTRAL_PORT", "MINA_CENTRAL_DEVICE_ID",
    ):
        monkeypatch.delenv(name, raising=False)
    with pytest.raises(SystemExit) as error:
        voice_input.main([])
    assert error.value.code == 2
    assert "MINA_CENTRAL_HOST" in capsys.readouterr().err
    with pytest.raises(SystemExit) as error:
        voice_input.main(["--central-host", "central.tailnet", "--transport-mode", "tailscale"])
    assert error.value.code == 2
    assert "MINA_CENTRAL_DEVICE_ID" in capsys.readouterr().err

    monkeypatch.setenv("MINA_CENTRAL_HOST", "192.168.1.20")
    with pytest.raises(SystemExit) as error:
        voice_input.main([])
    assert error.value.code == 2
    assert "MINA_CENTRAL_DEVICE_ID" in capsys.readouterr().err

    monkeypatch.setenv("MINA_CENTRAL_DEVICE_ID", "")
    with pytest.raises(SystemExit) as error:
        voice_input.main(["--central-host", "192.168.1.20"])
    assert error.value.code == 2
    assert "MINA_CENTRAL_DEVICE_ID" in capsys.readouterr().err


@pytest.mark.parametrize(
    "args,expected",
    [
        (["--central-host", "central.tailnet"], "private network IP address"),
        (["--central-host", "192.168.1.20", "--central-port", "0"], "valid port"),
    ],
)
def test_voice_input_rejects_invalid_lan_configuration(monkeypatch, capsys, args, expected):
    monkeypatch.delenv("MINA_CENTRAL_DEVICE_ID", raising=False)
    with pytest.raises(SystemExit) as error:
        voice_input.main(args)
    assert error.value.code == 2
    assert expected in capsys.readouterr().err


@pytest.mark.parametrize(
    "silence_env,silence_args,expected_silence",
    [
        (None, [], 1), ("2", [], 2),
        ("2", ["--silence-seconds", "4", "--central-host", "central.tailnet"], 4),
    ],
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
        def __init__(self, audio, capture, player, *, display=None):
            calls["client"] = (audio, capture, player)
            assert display is None

        async def run(self, websocket):
            raise SatelliteVoiceError("private message")

    class Transport:
        def __init__(self, host, port, device_id):
            calls["transport"] = (host, port, device_id)

        async def run(self, handler):
            with pytest.raises(SecureTransportError) as error:
                await handler("connection")
            assert "private" not in str(error.value)
            with pytest.raises(SecureTransportError):
                await handler("reconnection")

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


def test_optional_display_tracks_connections_and_reconnections():
    async def run():
        display = VoiceDisplayState()

        class Client:
            async def run(self, websocket):
                assert display.state == DisplayState.IDLE
                raise SatelliteVoiceError("private message")

        for connection in ("connection", "reconnection"):
            assert display.state == DisplayState.UNAVAILABLE
            with pytest.raises(SecureTransportError):
                await voice_input._handle_connection(
                    Client(), connection, lan_benchmark=False, display=display
                )
            assert display.state == DisplayState.UNAVAILABLE

    asyncio.run(run())


@pytest.mark.parametrize("failure", ["configuration", "dependency"])
def test_display_startup_failure_does_not_prevent_voice(monkeypatch, caplog, failure):
    seen = []

    class Client:
        def __init__(self, audio, capture, player, *, display=None):
            seen.append(display)

        async def run(self, websocket):
            pass

    class Transport:
        def __init__(self, *args):
            pass

        async def run(self, handler):
            await handler("connection")

    class Audio:
        def close(self):
            seen.append("closed")

    monkeypatch.setattr(voice_input, "OpenWakeWordDetector", lambda *args: object())
    monkeypatch.setattr(voice_input, "WebRtcVoiceActivityDetector", lambda: object())
    monkeypatch.setattr(voice_input, "JabraAudioPlayback", lambda **kwargs: object())
    monkeypatch.setattr(voice_input, "AlsaAudioDeviceBackend", lambda: object())
    monkeypatch.setattr(voice_input, "JabraAudioCapture", lambda *args, **kwargs: Audio())
    monkeypatch.setattr(voice_input, "PostWakeCapture", lambda *args, **kwargs: object())
    monkeypatch.setattr(voice_input, "SatelliteVoiceClient", Client)
    monkeypatch.setattr(voice_input, "SecureVoiceTransport", Transport)
    extra = ["--display", "--display-spi-bus", "invalid"]
    if failure == "dependency":
        monkeypatch.setitem(sys.modules, "mina.voice_display_gc9a01", None)
        extra = ["--display"]
    assert voice_input.main(ARGS + extra) == 0
    assert seen == [None, "closed"]
    expected = "Display SPI bus must be an integer" if failure == "configuration" else "Unable to start display"
    assert expected in caplog.text


def test_enabled_display_follows_the_service_lifecycle(monkeypatch):
    from mina import voice_display_gc9a01, voice_display_worker

    seen = []

    class Worker:
        def __init__(self, state, backend):
            self.state = state
            seen.append(("configuration", backend.config))

        def start(self):
            seen.append(("start", self.state.state))

        def stop(self):
            seen.append(("stop", self.state.state))

    class Backend:
        def __init__(self, config):
            self.config = config

    class Client:
        def __init__(self, audio, capture, player, *, display=None):
            self.display = display

        async def run(self, websocket):
            assert self.display.state == DisplayState.IDLE

    class Transport:
        def __init__(self, *args):
            pass

        async def run(self, handler):
            await handler("connection")

    monkeypatch.setattr(voice_input, "OpenWakeWordDetector", lambda *args: object())
    monkeypatch.setattr(voice_input, "WebRtcVoiceActivityDetector", lambda: object())
    monkeypatch.setattr(voice_input, "JabraAudioPlayback", lambda **kwargs: object())
    monkeypatch.setattr(voice_input, "AlsaAudioDeviceBackend", lambda: object())
    monkeypatch.setattr(
        voice_input, "JabraAudioCapture", lambda *args, **kwargs: SimpleNamespace(close=lambda: None)
    )
    monkeypatch.setattr(voice_input, "PostWakeCapture", lambda *args, **kwargs: object())
    monkeypatch.setattr(voice_input, "SatelliteVoiceClient", Client)
    monkeypatch.setattr(voice_input, "SecureVoiceTransport", Transport)
    monkeypatch.setattr(voice_display_gc9a01, "GC9A01Backend", Backend)
    monkeypatch.setattr(voice_display_worker, "VoiceDisplayWorker", Worker)
    assert voice_input.main(ARGS + ["--display", "--display-spi-bus", "1"]) == 0
    assert seen[0][1].bus == 1
    assert seen[1:] == [("start", DisplayState.UNAVAILABLE), ("stop", DisplayState.UNAVAILABLE)]


@pytest.mark.parametrize(
    "args,model_env,port_env,device_id,expected_host,expected_model,expected_port",
    [
        (
            ["--central-host", "192.168.1.20"], None, None, None,
            "192.168.1.20", "/opt/mina/models/mina.onnx", 8765,
        ),
        (
            ["--transport-mode", "lan-benchmark"], "env.onnx", "9876", "central-id",
            "192.168.1.21", "env.onnx", 9876,
        ),
        (
            ["--transport-mode", "lan-benchmark", "--wake-word-model", "cli.onnx",
             "--central-port", "6789"],
            "env.onnx", "9876", None, "192.168.1.21", "cli.onnx", 6789,
        ),
    ],
)
def test_voice_input_uses_lan_transport(
    monkeypatch, caplog, args, model_env, port_env, device_id,
    expected_host, expected_model, expected_port,
):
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

    def wake_word(model):
        calls["model"] = model
        return object()

    monkeypatch.setattr(voice_input, "OpenWakeWordDetector", wake_word)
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
    monkeypatch.setenv("MINA_CENTRAL_HOST", "192.168.1.21")
    for name, value in (
        ("MINA_WAKE_WORD_MODEL_PATH", model_env),
        ("MINA_CENTRAL_PORT", port_env),
        ("MINA_CENTRAL_DEVICE_ID", device_id),
    ):
        if value is None:
            monkeypatch.delenv(name, raising=False)
        else:
            monkeypatch.setenv(name, value)

    assert voice_input.main(args) == 0
    assert calls == {
        "model": Path(expected_model), "endpoint": (expected_host, expected_port),
        "ran": True, "closed": True,
    }
    assert "waiting for the LAN benchmark central" in caplog.text
    assert "unencrypted and unauthenticated" in caplog.text


def test_voice_input_surfaces_audio_startup_failure(monkeypatch, caplog):
    def fail(*args, **kwargs):
        raise AudioDeviceError("ALSA device unavailable")

    monkeypatch.setattr(voice_input, "OpenWakeWordDetector", lambda path: object())
    monkeypatch.setattr(voice_input, "WebRtcVoiceActivityDetector", lambda: object())
    monkeypatch.setattr(voice_input, "JabraAudioPlayback", fail)
    assert voice_input.main(ARGS) == 1
    assert "ALSA device unavailable" in caplog.text
