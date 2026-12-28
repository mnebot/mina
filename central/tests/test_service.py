from pathlib import Path

import pytest

from mina_central import service, tailscale


def test_lan_requires_explicit_address(capsys):
    with pytest.raises(SystemExit) as error:
        service.main(["--mode", "lan-benchmark"])
    assert error.value.code == 2
    assert "--address is required" in capsys.readouterr().err


def test_service_reports_prerequisite_failure_before_starting_listener(monkeypatch, caplog):
    monkeypatch.setattr(
        service.preflight, "check_prerequisites",
        lambda env, **kwargs: ["Tailscale unavailable"],
    )
    monkeypatch.setattr(service, "serve_voice", lambda *args: pytest.fail("Unexpected listener"))
    monkeypatch.setattr(
        service, "serve_lan_benchmark",
        lambda *args: pytest.fail("Unexpected LAN benchmark listener"),
    )
    assert service.main([]) == 1
    assert "Tailscale unavailable" in caplog.text
    assert "firewall and Tailscale policy are not checked" in caplog.text


def test_service_fails_closed_when_local_address_cannot_be_detected(monkeypatch, caplog):
    monkeypatch.setattr(service.preflight, "check_prerequisites", lambda env, **kwargs: [])

    def fail():
        raise tailscale.TailscaleError("No active local Tailscale address is available")

    monkeypatch.setattr(service.tailscale, "local_ipv4_address", fail)
    monkeypatch.setattr(service, "EncryptedHistory", lambda path: pytest.fail("Unexpected setup"))
    assert service.main([]) == 1
    assert "No active local Tailscale address is available" in caplog.text


@pytest.mark.parametrize(
    "mode_arguments,address,require_tailscale,use_defaults",
    [
        ([], "100.64.1.2", True, True),
        ([], "100.64.1.2", True, False),
        (["--mode", "lan-benchmark"], "192.168.1.20", False, False),
    ],
)
def test_service_wires_local_models_and_selected_listener(
    monkeypatch, caplog, mode_arguments, address, require_tailscale, use_defaults
):
    calls = {}
    prerequisite_calls = {}
    monkeypatch.setenv("MINA_STT_MODEL_DIR", "whisper")
    monkeypatch.setenv("MINA_PIPER_MODEL", "ona.onnx")
    monkeypatch.setenv("MINA_OLLAMA_MODEL", "catala")
    monkeypatch.setattr(
        service.preflight, "check_prerequisites",
        lambda env, **kwargs: prerequisite_calls.update(kwargs) or [],
    )

    class History:
        def __init__(self, path):
            calls["history"] = path

        def snapshot(self):
            calls["unlocked"] = True

    async def serve(address, port, allowlist, handler):
        calls["listener"] = (address, port, allowlist, handler)

    async def serve_lan(address, port, handler):
        calls["lan_listener"] = (address, port, handler)

    monkeypatch.setattr(service, "EncryptedHistory", History)
    monkeypatch.setattr(service, "CatalanSpeechRecognition", lambda path: ("stt", path))
    monkeypatch.setattr(service, "CatalanSpeechSynthesis", lambda path: ("tts", path))
    monkeypatch.setattr(service, "LocalOllama", lambda model: ("model", model))
    monkeypatch.setattr(service, "VoicePipeline", lambda *args: ("pipeline", args))
    monkeypatch.setattr(service, "serve_voice", serve)
    monkeypatch.setattr(service, "serve_lan_benchmark", serve_lan)
    def detect_address():
        calls["detected"] = True
        return address

    monkeypatch.setattr(service.tailscale, "local_ipv4_address", detect_address)
    arguments = [] if use_defaults else [
        *mode_arguments, "--address", address, "--port", "9876", "--history", "history.enc",
        "--authorized-devices", "devices.json", "--firewall-confirmed",
    ]
    assert service.main(arguments) == 0
    assert calls["unlocked"]
    assert ("detected" in calls) is use_defaults
    assert calls["history"] == (Path(r"C:\mina\history.enc") if use_defaults else Path("history.enc"))
    assert prerequisite_calls == {"require_tailscale": require_tailscale}
    if require_tailscale:
        selected_address, port, allowlist, handler = calls["listener"]
        assert allowlist == (
            Path(r"C:\mina\authorized-devices.json") if use_defaults else Path("devices.json")
        )
        assert "firewall and Tailscale policy are not checked" in caplog.text
    else:
        assert "unencrypted and unauthenticated" in caplog.text
        selected_address, port, handler = calls["lan_listener"]
    assert (selected_address, port) == (address, 8765 if use_defaults else 9876)
    assert handler.keywords["pipeline"][1][1] == ("model", "catala")
