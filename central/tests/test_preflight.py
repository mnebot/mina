import http.client
from pathlib import Path

from mina_central import preflight


def test_model_files_require_complete_local_files(tmp_path: Path) -> None:
    assert len(preflight._check_model_files({})) == 2
    model = tmp_path / "whisper"
    model.mkdir()
    voice = tmp_path / "ona.onnx"
    environ = {"MINA_STT_MODEL_DIR": str(model), "MINA_PIPER_MODEL": str(voice)}
    assert len(preflight._check_model_files(environ)) == 2
    for name in ("model.bin", "config.json", "tokenizer.json"):
        (model / name).touch()
    voice.touch()
    Path(str(voice) + ".json").touch()
    assert preflight._check_model_files(environ) == []


def test_tailscale_failure_is_reported_without_process_output(monkeypatch) -> None:
    def fail():
        raise preflight.tailscale.TailscaleError("private")

    monkeypatch.setattr(preflight.tailscale, "backend_running", fail)
    assert preflight._check_tailscale() == ["Tailscale status could not be checked"]


def test_tailscale_must_be_running(monkeypatch) -> None:
    for state, expected in ((False, ["Tailscale is not connected"]), (True, [])):
        monkeypatch.setattr(preflight.tailscale, "backend_running", lambda: state)
        assert preflight._check_tailscale() == expected


def test_lan_benchmark_prerequisites_skip_tailscale_lookup(monkeypatch) -> None:
    def unexpected_tailscale_check():
        raise AssertionError("Unexpected Tailscale lookup")

    monkeypatch.setattr(preflight, "_check_imports", lambda: [])
    monkeypatch.setattr(preflight, "_check_model_files", lambda environ: [])
    monkeypatch.setattr(preflight, "_check_tailscale", unexpected_tailscale_check)
    monkeypatch.setattr(preflight, "_check_ollama", lambda model: [])
    assert preflight.check_prerequisites({}, require_tailscale=False) == []


def test_ollama_check_uses_only_loopback_and_does_not_infer(monkeypatch) -> None:
    requests = []

    class Response:
        status = 200

        def read(self, size):
            return b'{"models":[{"name":"catala:latest"}]}'

    class Connection:
        def __init__(self, host, port, timeout):
            requests.append((host, port))

        def request(self, method, path):
            requests.append((method, path))

        def getresponse(self):
            return Response()

        def close(self):
            pass

    monkeypatch.setattr(http.client, "HTTPConnection", Connection)
    assert preflight._check_ollama("catala") == []
    assert requests == [("127.0.0.1", 11434), ("GET", "/api/tags")]
    assert preflight._check_ollama("missing") == ["Local Ollama model is unavailable: missing"]


def test_unavailable_ollama_is_reported(monkeypatch) -> None:
    def unavailable(*args, **kwargs):
        raise OSError("private")

    class Connection:
        request = unavailable

        def __init__(self, *args, **kwargs):
            pass

        def close(self):
            pass

    monkeypatch.setattr(http.client, "HTTPConnection", Connection)
    assert preflight._check_ollama("catala") == [
        "Local Ollama is unavailable or returned invalid data"
    ]
