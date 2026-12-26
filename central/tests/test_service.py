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
    monkeypatch.setattr(
        service.preflight, "check_prerequisites",
        lambda env, **kwargs: ["Tailscale unavailable"],
    )
    monkeypatch.setattr(service, "serve_voice", lambda *args: pytest.fail("Unexpected listener"))
    monkeypatch.setattr(
        service, "serve_lan_benchmark",
        lambda *args: pytest.fail("Unexpected LAN benchmark listener"),
    )
    assert service.main([*ARGS, "--firewall-confirmed"]) == 1
    assert "Tailscale unavailable" in caplog.text


@pytest.mark.parametrize(
    "mode_arguments,address,require_tailscale",
    [([], "100.64.1.2", True), (["--mode", "lan-benchmark"], "192.168.1.20", False)],
)
def test_service_wires_local_models_and_selected_listener(
    monkeypatch, caplog, mode_arguments, address, require_tailscale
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
    arguments = [
        *mode_arguments, "--address", address, "--port", "8765", "--history", "history.enc",
    ]
    if require_tailscale:
        arguments.extend(["--authorized-devices", "devices.json", "--firewall-confirmed"])
    assert service.main(arguments) == 0
    assert calls["unlocked"]
    assert prerequisite_calls == {"require_tailscale": require_tailscale}
    if require_tailscale:
        selected_address, port, _, handler = calls["listener"]
    else:
        assert "unencrypted and unauthenticated" in caplog.text
        selected_address, port, handler = calls["lan_listener"]
    assert (selected_address, port) == (address, 8765)
    assert handler.keywords["pipeline"][1][1] == ("model", "catala")
