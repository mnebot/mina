"""Check local prerequisites without starting voice inference."""

import http.client
import importlib
import json
import os
from pathlib import Path
import sys

from mina_central import tailscale


def _check_imports() -> list[str]:
    errors = []
    modules = (
        "cryptography", "faster_whisper", "filelock", "piper_tts", "websockets",
        "jsonschema", "httpx", "soxr",
    )
    if sys.platform == "win32":
        modules += ("win32crypt",)
    for module in modules:
        try:
            importlib.import_module(module)
        except (ImportError, OSError):
            errors.append(f"Cannot load dependency: {module}")
    return errors


def _check_model_files(environ: dict[str, str]) -> list[str]:
    errors = []
    stt = environ.get("MINA_STT_MODEL_DIR", "").strip()
    if not stt:
        errors.append("Set MINA_STT_MODEL_DIR to a local faster-whisper model directory")
    elif any(not (Path(stt) / name).is_file() for name in ("model.bin", "config.json", "tokenizer.json")):
        errors.append("MINA_STT_MODEL_DIR must contain model.bin, config.json and tokenizer.json")

    piper = environ.get("MINA_PIPER_MODEL", "").strip()
    if not piper:
        errors.append("Set MINA_PIPER_MODEL to the local Ona .onnx file")
    elif not Path(piper).is_file() or not Path(piper + ".json").is_file():
        errors.append("MINA_PIPER_MODEL and its .onnx.json configuration must exist")
    return errors


def _check_tailscale() -> list[str]:
    try:
        running = tailscale.backend_running()
    except tailscale.TailscaleError:
        return ["Tailscale status could not be checked"]
    if not running:
        return ["Tailscale is not connected"]
    return []


def _check_ollama(model: str) -> list[str]:
    connection = http.client.HTTPConnection("127.0.0.1", 11434, timeout=5)
    try:
        connection.request("GET", "/api/tags")
        response = connection.getresponse()
        if response.status != 200:
            return ["Local Ollama did not return its model list"]
        body = response.read(2_000_001)
        if len(body) > 2_000_000:
            return ["Local Ollama model list exceeds the limit"]
        payload = json.loads(body)
    except (OSError, http.client.HTTPException, ValueError):
        return ["Local Ollama is unavailable or returned invalid data"]
    finally:
        connection.close()
    if not isinstance(payload, dict) or not isinstance(payload.get("models"), list):
        return ["Local Ollama returned an invalid model list"]
    names = {
        entry.get("name")
        for entry in payload["models"]
        if isinstance(entry, dict) and isinstance(entry.get("name"), str)
    }
    if model not in names and (":" in model or f"{model}:latest" not in names):
        return [f"Local Ollama model is unavailable: {model}"]
    return []


def check_prerequisites(
    environ: dict[str, str], *, require_tailscale: bool = True
) -> list[str]:
    errors = []
    if sys.platform != "win32":
        errors.append("The central service requires Windows")
    errors.extend(_check_imports())
    errors.extend(_check_model_files(environ))
    if require_tailscale:
        errors.extend(_check_tailscale())
    model = environ.get("MINA_OLLAMA_MODEL", "catala").strip()
    if not model:
        errors.append("MINA_OLLAMA_MODEL must not be empty")
    else:
        errors.extend(_check_ollama(model))
    return errors


def main() -> int:
    errors = check_prerequisites(dict(os.environ))
    if errors:
        for error in errors:
            print(f"ERROR: {error}", file=sys.stderr)
        return 1
    print("Local prerequisites are available; no inference was started.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
