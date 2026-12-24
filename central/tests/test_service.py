import pytest

from mina_central import service


ARGS = [
    "--address", "100.64.1.2", "--port", "8765",
    "--authorized-devices", "devices.json", "--history", "history.enc",
]


def test_service_refuses_to_listen_without_network_confirmation(monkeypatch, capsys):
    monkeypatch.setattr(
        service.preflight, "check_prerequisites", lambda env: pytest.fail("Unexpected setup")
    )
    with pytest.raises(SystemExit) as error:
        service.main(ARGS)
    assert error.value.code == 2
    assert "Windows firewall" in capsys.readouterr().err


def test_service_reports_prerequisite_failure_before_starting_listener(monkeypatch, caplog):
    monkeypatch.setattr(service.preflight, "check_prerequisites", lambda env: ["Tailscale unavailable"])
    monkeypatch.setattr(service, "serve_voice", lambda *args: pytest.fail("Unexpected listener"))
    assert service.main([*ARGS, "--firewall-confirmed"]) == 1
    assert "Tailscale unavailable" in caplog.text


def test_service_wires_local_models_history_and_authorized_listener(monkeypatch):
    calls = {}
    monkeypatch.setenv("MINA_STT_MODEL_DIR", "whisper")
    monkeypatch.setenv("MINA_PIPER_MODEL", "ona.onnx")
    monkeypatch.setenv("MINA_OLLAMA_MODEL", "catala")
    monkeypatch.setattr(service.preflight, "check_prerequisites", lambda env: [])

    class History:
        def __init__(self, path):
            calls["history"] = path

        def snapshot(self):
            calls["unlocked"] = True

    async def serve(address, port, allowlist, handler):
        calls["listener"] = (address, port, allowlist, handler)

    monkeypatch.setattr(service, "EncryptedHistory", History)
    monkeypatch.setattr(service, "CatalanSpeechRecognition", lambda path: ("stt", path))
    monkeypatch.setattr(service, "CatalanSpeechSynthesis", lambda path: ("tts", path))
    monkeypatch.setattr(service, "LocalOllama", lambda model: ("model", model))
    monkeypatch.setattr(service, "VoicePipeline", lambda *args: ("pipeline", args))
    monkeypatch.setattr(service, "serve_voice", serve)
    assert service.main([*ARGS, "--firewall-confirmed"]) == 0
    assert calls["unlocked"]
    address, port, _, handler = calls["listener"]
    assert (address, port) == ("100.64.1.2", 8765)
    assert handler.keywords["pipeline"][1][1] == ("model", "catala")
