#!/usr/bin/env python3
"""Provision the optional, local Mina voice-input service."""

from __future__ import annotations

import argparse
import logging
import os
import subprocess
import sys
import tempfile
from pathlib import Path, PurePosixPath
from typing import Callable, Sequence


DEFAULT_WHISPER_MODEL_ID = "onnx-community/whisper-small"
DEFAULT_WHISPER_CACHE = PurePosixPath("/opt/mina/models/huggingface")
DEFAULT_WAKE_WORD_MODEL = PurePosixPath("/opt/mina/models/mina.onnx")
DEFAULT_ENV_FILE = PurePosixPath("/etc/mina/voice-input.env")
DEFAULT_SOCKET_PATH = PurePosixPath("/run/mina/mina.sock")
CPU_WHEEL_INDEX = "https://download.pytorch.org/whl/cpu"

WHISPER_FILES = (
    "added_tokens.json",
    "config.json",
    "generation_config.json",
    "merges.txt",
    "normalizer.json",
    "preprocessor_config.json",
    "special_tokens_map.json",
    "tokenizer.json",
    "tokenizer_config.json",
    "vocab.json",
    "onnx/decoder_model_int8.onnx",
    "onnx/decoder_with_past_model_int8.onnx",
    "onnx/encoder_model_int8.onnx",
)

DOWNLOAD_MODELS_SCRIPT = """
import sys
from huggingface_hub import snapshot_download
from openwakeword.utils import download_models

files = {files!r}
snapshot = snapshot_download(
    repo_id=sys.argv[1],
    cache_dir=sys.argv[2],
    allow_patterns=list(files),
)
download_models(model_names=["mina"])
print(snapshot)
"""

VALIDATE_WAKE_WORD_SCRIPT = """
import sys
from pathlib import Path
from mina.wakeword import OpenWakeWordDetector

OpenWakeWordDetector(Path(sys.argv[1]))
"""

logger = logging.getLogger("mina.voice_bootstrap")
CommandRunner = Callable[..., subprocess.CompletedProcess[str]]


class BootstrapError(RuntimeError):
    """A required voice-input setup prerequisite is unavailable."""


def _system_path(root: Path, path: Path | PurePosixPath) -> Path:
    return root.joinpath(*path.parts[1:])


def _reject_symlink_components(path: Path, root: Path) -> None:
    current = root
    for component in path.relative_to(root).parts:
        current = current / component
        if current.is_symlink():
            raise BootstrapError(f"Unsafe symbolic link in setup path: {current}")


def _run(
    command: Sequence[str],
    *,
    runner: CommandRunner,
    capture_output: bool = False,
    check: bool = True,
) -> subprocess.CompletedProcess[str]:
    return runner(
        list(command),
        check=check,
        text=True,
        capture_output=capture_output,
    )


def _systemd_value(value: str) -> str:
    if "\n" in value or "\r" in value:
        raise BootstrapError("Voice environment values must not contain newlines")
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _install_file(
    source: Path,
    destination: Path,
    *,
    group: str,
    mode: str,
    runner: CommandRunner,
) -> None:
    temporary = destination.with_name(
        f".{destination.name}.next.{os.getpid()}"
    )
    if temporary.exists() or temporary.is_symlink():
        raise BootstrapError(f"Temporary setup path already exists: {temporary}")

    try:
        _run(
            [
                "install",
                "--owner",
                "root",
                "--group",
                group,
                "--mode",
                mode,
                str(source),
                str(temporary),
            ],
            runner=runner,
        )
        os.replace(temporary, destination)
    finally:
        temporary.unlink(missing_ok=True)


def _write_environment(
    path: Path,
    *,
    audio_device_name: str,
    wake_word_model: Path,
    whisper_model_id: str,
    whisper_cache: Path,
    socket_path: Path,
    runner: CommandRunner,
) -> None:
    values = (
        ("MINA_AUDIO_DEVICE_NAME", audio_device_name),
        ("MINA_WAKE_WORD_MODEL_PATH", str(wake_word_model)),
        ("MINA_WHISPER_MODEL_ID", whisper_model_id),
        ("MINA_WHISPER_MODEL_CACHE", str(whisper_cache)),
        ("HF_HOME", str(whisper_cache)),
        ("MINA_SOCKET_PATH", str(socket_path)),
    )
    descriptor, temporary_name = tempfile.mkstemp(
        dir=path.parent,
        prefix=f".{path.name}.source.",
        text=True,
    )
    temporary_source = Path(temporary_name)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as file:
            file.write(
                "".join(
                    f"{key}={_systemd_value(value)}\n" for key, value in values
                )
            )
        _install_file(
            temporary_source,
            path,
            group="mina",
            mode="0640",
            runner=runner,
        )
    finally:
        temporary_source.unlink(missing_ok=True)


def bootstrap(
    *,
    wake_word_model_source: Path | None,
    whisper_model_id: str = DEFAULT_WHISPER_MODEL_ID,
    whisper_cache: Path | PurePosixPath = DEFAULT_WHISPER_CACHE,
    audio_device_name: str = "Jabra SPEAK 510",
    socket_path: Path | PurePosixPath = DEFAULT_SOCKET_PATH,
    root: Path = Path("/"),
    runner: CommandRunner = subprocess.run,
) -> None:
    root = root.resolve()
    python = _system_path(root, Path("/opt/mina/current/bin/python"))
    service_unit = _system_path(
        root, Path("/etc/systemd/system/mina-voice-input.service")
    )
    wake_word_model = _system_path(root, DEFAULT_WAKE_WORD_MODEL)
    environment_file = _system_path(root, DEFAULT_ENV_FILE)
    models_directory = wake_word_model.parent

    if not service_unit.exists() and not service_unit.is_symlink():
        raise BootstrapError(
            "mina-voice-input.service is not installed; run the Mina service setup first"
        )

    disable_result = _run(
        ["systemctl", "disable", "--now", "mina-voice-input.service"],
        runner=runner,
        check=False,
    )
    if disable_result.returncode:
        detail = (disable_result.stderr or "").strip()
        raise BootstrapError(
            "Unable to leave mina-voice-input.service disabled"
            + (f": {detail}" if detail else "")
        )
    if not service_unit.is_file() or service_unit.is_symlink():
        raise BootstrapError("Installed mina-voice-input.service is unsafe")

    if (
        wake_word_model_source is None
        or not wake_word_model_source.is_file()
        or wake_word_model_source.is_symlink()
        or wake_word_model_source.stat().st_size == 0
    ):
        raise BootstrapError(
            "A local `mina` wake-word model is required; set "
            "MINA_WAKE_WORD_MODEL_SOURCE to a compatible ONNX model file"
        )
    if not whisper_cache.is_absolute() or not socket_path.is_absolute():
        raise BootstrapError("Whisper cache and Mina socket paths must be absolute")
    if not whisper_model_id.strip():
        raise BootstrapError("MINA_WHISPER_MODEL_ID must not be empty")
    try:
        whisper_cache.relative_to(DEFAULT_WAKE_WORD_MODEL.parent)
    except ValueError as error:
        raise BootstrapError(
            "MINA_WHISPER_MODEL_CACHE must be inside /opt/mina/models"
        ) from error
    try:
        socket_path.relative_to(PurePosixPath("/run/mina"))
    except ValueError as error:
        raise BootstrapError("MINA_SOCKET_PATH must be inside /run/mina") from error
    for value in (
        whisper_model_id,
        audio_device_name,
        str(whisper_cache),
        str(socket_path),
    ):
        _systemd_value(value)
    whisper_cache_path = _system_path(root, whisper_cache)
    for path in (models_directory, whisper_cache_path, environment_file.parent):
        _reject_symlink_components(path, root)
    if not python.is_file() or not os.access(python, os.X_OK):
        raise BootstrapError(
            "Mina is not deployed; install a candidate before bootstrapping voice input"
        )

    _run(["id", "-u", "mina"], runner=runner)
    _run(["getent", "group", "mina"], runner=runner)
    _run(["systemctl", "is-active", "--quiet", "mina.service"], runner=runner)

    portaudio_status = _run(
        ["dpkg-query", "-W", "-f=${Status}", "libportaudio2"],
        runner=runner,
        capture_output=True,
        check=False,
    )
    if (
        portaudio_status.returncode
        or portaudio_status.stdout.strip() != "install ok installed"
    ):
        _run(["apt-get", "update"], runner=runner)
        _run(
            [
                "apt-get",
                "install",
                "--yes",
                "--no-install-recommends",
                "libportaudio2",
            ],
            runner=runner,
        )
    _run(
        [
            "install",
            "-d",
            "--owner",
            "root",
            "--group",
            "mina",
            "--mode",
            "0750",
            str(models_directory),
            str(whisper_cache_path),
            str(_system_path(root, DEFAULT_ENV_FILE.parent)),
        ],
        runner=runner,
    )

    pip = [
        str(python),
        "-m",
        "pip",
        "install",
        "--disable-pip-version-check",
        "--no-cache-dir",
    ]
    _run(
        pip
        + [
            "--index-url",
            "https://pypi.org/simple",
            "--extra-index-url",
            CPU_WHEEL_INDEX,
            "optimum-onnx[onnxruntime]==0.1.0",
            "transformers==4.57.1",
            "sounddevice==0.5.6",
            "scipy>=1.3,<2",
            "scikit-learn>=1,<2",
        ],
        runner=runner,
    )
    # Mina uses OpenWakeWord's ONNX backend; tflite-runtime is not used and has
    # no compatible Python 3.13 ARM64 wheel.
    _run(
        pip + ["--no-deps", "openwakeword==0.6.0"],
        runner=runner,
    )

    download_script = DOWNLOAD_MODELS_SCRIPT.format(files=WHISPER_FILES)
    download_result = _run(
        [
            str(python),
            "-c",
            download_script,
            whisper_model_id,
            str(whisper_cache_path),
        ],
        runner=runner,
        capture_output=True,
    )
    snapshot_path_text = download_result.stdout.strip()
    if not snapshot_path_text:
        raise BootstrapError("Whisper model download did not report its cache path")
    snapshot_path = Path(snapshot_path_text.splitlines()[-1])
    missing_files = [
        filename
        for filename in WHISPER_FILES
        if not (snapshot_path / filename).is_file()
        or (snapshot_path / filename).stat().st_size == 0
    ]
    if missing_files:
        raise BootstrapError(
            "Whisper model cache is incomplete: " + ", ".join(missing_files)
        )
    _run(
        ["chown", "--recursive", "mina:mina", str(whisper_cache_path)],
        runner=runner,
    )

    _install_file(
        wake_word_model_source,
        wake_word_model,
        group="mina",
        mode="0640",
        runner=runner,
    )
    _run(
        [str(python), "-c", VALIDATE_WAKE_WORD_SCRIPT, str(wake_word_model)],
        runner=runner,
    )

    _write_environment(
        environment_file,
        audio_device_name=audio_device_name,
        wake_word_model=wake_word_model,
        whisper_model_id=whisper_model_id,
        whisper_cache=whisper_cache_path,
        socket_path=socket_path,
        runner=runner,
    )
    _run(["systemctl", "daemon-reload"], runner=runner)
    _run(
        ["systemctl", "enable", "--now", "mina-voice-input.service"],
        runner=runner,
    )


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Install and enable Mina's local voice-input service"
    )
    parser.add_argument(
        "--wake-word-model",
        type=Path,
        default=os.environ.get("MINA_WAKE_WORD_MODEL_SOURCE"),
        help="source ONNX model trained for the wake phrase 'mina'",
    )
    parser.add_argument(
        "--whisper-model-id",
        default=os.environ.get("MINA_WHISPER_MODEL_ID", DEFAULT_WHISPER_MODEL_ID),
    )
    parser.add_argument(
        "--whisper-cache",
        type=Path,
        default=Path(
            os.environ.get("MINA_WHISPER_MODEL_CACHE", str(DEFAULT_WHISPER_CACHE))
        ),
    )
    parser.add_argument(
        "--audio-device",
        default=os.environ.get("MINA_AUDIO_DEVICE_NAME", "Jabra SPEAK 510"),
    )
    parser.add_argument(
        "--socket-path",
        type=Path,
        default=Path(os.environ.get("MINA_SOCKET_PATH", str(DEFAULT_SOCKET_PATH))),
    )
    arguments = parser.parse_args(argv)

    if os.name != "posix" or os.geteuid() != 0:
        parser.error("run this bootstrap as root on the Mina Linux target")

    try:
        bootstrap(
            wake_word_model_source=arguments.wake_word_model,
            whisper_model_id=arguments.whisper_model_id,
            whisper_cache=arguments.whisper_cache,
            audio_device_name=arguments.audio_device,
            socket_path=arguments.socket_path,
        )
    except BootstrapError as error:
        logger.error("%s", error)
        return 1
    except subprocess.CalledProcessError as error:
        detail = (error.stderr or error.stdout or "").strip()
        if detail:
            logger.error("Voice bootstrap command failed (%s): %s", error.returncode, detail)
        else:
            logger.error("Voice bootstrap command failed with status %s", error.returncode)
        return 1
    except OSError as error:
        logger.error("Unable to complete voice bootstrap: %s", error)
        return 1

    logger.info("Mina local voice-input service is installed and enabled")
    return 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    sys.exit(main())
