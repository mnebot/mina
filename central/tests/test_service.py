import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

from mina_central import service, tailscale


def test_service_logs_include_local_timestamp_with_milliseconds():
    env = os.environ.copy()
    env["PYTHONPATH"] = str(Path(__file__).resolve().parents[1] / "src")
    result = subprocess.run(
        [
            sys.executable, "-c",
            "from mina_central import service; "
            "service.preflight.check_prerequisites = lambda *a, **k: ['test prerequisite']; "
            "service.main([])",
        ],
        capture_output=True, text=True, check=True, env=env, timeout=30,
    )
    assert re.search(
        r"(?m)^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}\.\d{3} "
        r"ERROR test prerequisite$",
        result.stderr,
    )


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
    monkeypatch.setattr(
        service, "CatalanSpeechRecognition", lambda path, **kwargs: pytest.fail("Unexpected setup")
    )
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

    async def serve(address, port, allowlist, handler):
        calls["listener"] = (address, port, allowlist, handler)

    async def serve_lan(address, port, handler):
        calls["lan_listener"] = (address, port, handler)

    monkeypatch.setattr(service, "CatalanSpeechRecognition", lambda path, **kwargs: ("stt", path, kwargs))
    monkeypatch.setattr(service, "CatalanSpeechSynthesis", lambda path: ("tts", path))
    monkeypatch.setattr(
        service, "LocalOllama",
        lambda model, *, disable_thinking: ("model", model, disable_thinking),
    )
    monkeypatch.setattr(
        service, "VoicePipeline", lambda *args, **kwargs: ("pipeline", args, kwargs)
    )
    monkeypatch.setattr(service, "serve_voice", serve)
    monkeypatch.setattr(service, "serve_lan_benchmark", serve_lan)
    def detect_address():
        calls["detected"] = True
        return address

    monkeypatch.setattr(service.tailscale, "local_ipv4_address", detect_address)
    arguments = [] if use_defaults else [
        *mode_arguments, "--address", address, "--port", "9876",
        "--authorized-devices", "devices.json", "--firewall-confirmed",
    ]
    assert service.main(arguments) == 0
    assert ("detected" in calls) is use_defaults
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
    assert handler.keywords["pipeline"][1][1] == ("model", "catala", False)
    assert handler.keywords["pipeline"][2] == {"log_conversation": False}


def test_service_passes_diagnostic_and_no_thinking_options(monkeypatch, caplog):
    monkeypatch.setattr(service.preflight, "check_prerequisites", lambda env, **kwargs: [])
    monkeypatch.setenv("MINA_STT_MODEL_DIR", "whisper")
    monkeypatch.setenv("MINA_PIPER_MODEL", "ona.onnx")

    async def serve(address, port, allowlist, handler):
        assert handler.keywords["pipeline"] is True

    monkeypatch.setattr(service, "CatalanSpeechRecognition", lambda path, **kwargs: None)
    monkeypatch.setattr(service, "CatalanSpeechSynthesis", lambda path: None)
    monkeypatch.setattr(service, "LocalOllama", lambda model, *, disable_thinking: disable_thinking)
    monkeypatch.setattr(
        service, "VoicePipeline",
        lambda stt, model, tts, *, log_conversation: model and log_conversation,
    )
    monkeypatch.setattr(service, "serve_voice", serve)
    assert service.main([
        "--address", "100.64.1.2", "--no-thinking", "--log-conversation"
    ]) == 0
    assert "Conversation text logging is enabled" in caplog.text


def test_service_passes_ollama_options_and_keep_alive(monkeypatch, tmp_path):
    options_file = tmp_path / "options.json"
    options_file.write_text('{"num_ctx": 1024, "num_thread": 4, "num_predict": 90}', encoding="utf-8")
    captured = {}
    monkeypatch.setattr(service.preflight, "check_prerequisites", lambda env, **kwargs: [])
    monkeypatch.setenv("MINA_STT_MODEL_DIR", "whisper")
    monkeypatch.setenv("MINA_PIPER_MODEL", "ona.onnx")

    def fake_ollama(model, **kwargs):
        captured["model"] = model
        captured["kwargs"] = kwargs
        return "ollama"

    async def serve(address, port, allowlist, handler):
        assert handler.keywords["pipeline"] == "pipeline"

    monkeypatch.setattr(service, "CatalanSpeechRecognition", lambda path, **kwargs: None)
    monkeypatch.setattr(service, "CatalanSpeechSynthesis", lambda path: None)
    monkeypatch.setattr(service, "LocalOllama", fake_ollama)
    monkeypatch.setattr(service, "VoicePipeline", lambda *args, **kwargs: "pipeline")
    monkeypatch.setattr(service, "serve_voice", serve)
    assert service.main([
        "--address", "100.64.1.2",
        "--ollama-keep-alive", "30m",
        "--ollama-options", str(options_file),
    ]) == 0
    assert captured == {
        "model": "catala",
        "kwargs": {
            "disable_thinking": False,
            "options": {"num_ctx": 1024, "num_thread": 4, "num_predict": 90},
            "keep_alive": "30m",
        },
    }


def test_service_rejects_invalid_ollama_options_file(tmp_path, capsys):
    bad_file = tmp_path / "bad.json"
    bad_file.write_text('["not-an-object"]', encoding="utf-8")
    with pytest.raises(SystemExit) as error:
        service.main(["--address", "100.64.1.2", "--ollama-options", str(bad_file)])
    assert error.value.code == 2
    assert "JSON object" in capsys.readouterr().err


def test_service_rejects_missing_ollama_options_file(tmp_path, capsys):
    with pytest.raises(SystemExit) as error:
        service.main(["--address", "100.64.1.2", "--ollama-options", str(tmp_path / "missing.json")])
    assert error.value.code == 2
    assert "Unable to read Ollama options file" in capsys.readouterr().err


def test_service_passes_stt_cli_options_without_logging_prompt(monkeypatch, tmp_path, caplog):
    model_dir = tmp_path / "whisper-small"
    captured = {}
    checked_env = {}

    def fake_preflight(env, **kwargs):
        checked_env.update(env)
        return []

    def fake_stt(path, **kwargs):
        captured["path"] = path
        captured["kwargs"] = kwargs
        return "stt"

    async def serve(address, port, allowlist, handler):
        assert handler.keywords["pipeline"] == "pipeline"

    monkeypatch.setenv("MINA_STT_MODEL_DIR", "old-whisper")
    monkeypatch.setenv("MINA_PIPER_MODEL", "ona.onnx")
    monkeypatch.setattr(service.preflight, "check_prerequisites", fake_preflight)
    monkeypatch.setattr(service, "CatalanSpeechRecognition", fake_stt)
    monkeypatch.setattr(service, "CatalanSpeechSynthesis", lambda path: None)
    monkeypatch.setattr(service, "LocalOllama", lambda model, **kwargs: "ollama")
    monkeypatch.setattr(service, "VoicePipeline", lambda *args, **kwargs: "pipeline")
    monkeypatch.setattr(service, "serve_voice", serve)
    caplog.set_level("INFO")
    assert service.main([
        "--address", "100.64.1.2",
        "--stt-model-dir", str(model_dir),
        "--stt-cpu-threads", "3",
        "--stt-beam-size", "2",
        "--stt-compute-type", "int8_float32",
        "--stt-initial-prompt", "prompt secret de prova",
        "--stt-vad-filter",
    ]) == 0
    assert checked_env["MINA_STT_MODEL_DIR"] == str(model_dir)
    assert os.environ["MINA_STT_MODEL_DIR"] == "old-whisper"
    assert captured == {
        "path": model_dir,
        "kwargs": {
            "compute_type": "int8_float32",
            "cpu_threads": 3,
            "beam_size": 2,
            "initial_prompt": "prompt secret de prova",
            "vad_filter": True,
        },
    }
    assert "STT config cpu_threads=3 beam_size=2 compute_type=int8_float32 vad_filter=True has_prompt=True" in caplog.text
    assert "prompt secret de prova" not in caplog.text


@pytest.mark.parametrize(
    "args,expected_error",
    [
        (["--address", "100.64.1.2", "--stt-cpu-threads", "0"], "--stt-cpu-threads"),
        (["--address", "100.64.1.2", "--stt-beam-size", "0"], "--stt-beam-size"),
        (["--address", "100.64.1.2", "--stt-compute-type", "  "], "--stt-compute-type"),
    ],
)
def test_service_rejects_invalid_stt_cli_options(args, expected_error, capsys):
    with pytest.raises(SystemExit) as error:
        service.main(args)
    assert error.value.code == 2
    assert expected_error in capsys.readouterr().err
