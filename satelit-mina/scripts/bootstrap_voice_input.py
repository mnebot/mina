#!/usr/bin/env python3
"""Provision the Tailscale-only Mina satellite voice service."""

from __future__ import annotations

import argparse
import logging
import os
import shlex
import subprocess
import sys
import tempfile
from pathlib import Path, PurePosixPath
from typing import Callable, Sequence


DEFAULT_WAKE_WORD_MODEL = PurePosixPath("/opt/mina/models/mina.onnx")
DEFAULT_ENV_FILE = PurePosixPath("/etc/mina/voice-input.env")
_SETTINGS = {
    "MINA_AUDIO_DEVICE_NAME", "MINA_WAKE_WORD_MODEL_PATH", "MINA_CENTRAL_HOST",
    "MINA_CENTRAL_PORT", "MINA_CENTRAL_DEVICE_ID", "MINA_SILENCE_SECONDS",
}

DOWNLOAD_WAKE_ASSETS = """
from openwakeword.utils import download_models
download_models(model_names=["mina"])
"""
VALIDATE_WAKE_WORD = """
import sys
from pathlib import Path
from mina.wakeword import OpenWakeWordDetector
OpenWakeWordDetector(Path(sys.argv[1]))
"""
VALIDATE_DEVICES_AND_TRANSPORT = """
import asyncio
import sys
from mina.audio import AlsaAudioDeviceBackend, JabraAudioCapture, WebRtcVoiceActivityDetector
from mina.secure_transport import SecureVoiceTransport
from mina.voice_playback import JabraAudioPlayback

async def check():
    player = JabraAudioPlayback(device_name=sys.argv[1])
    await player.start("preflight", 48000)
    await player.stop()
    audio = JabraAudioCapture(
        AlsaAudioDeviceBackend(), device_name=sys.argv[1], vad=WebRtcVoiceActivityDetector()
    )
    audio.close()
    transport = SecureVoiceTransport(sys.argv[2], int(sys.argv[3]), sys.argv[4])
    async with transport.connect_once():
        pass

asyncio.run(check())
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
    command: Sequence[str], *, runner: CommandRunner,
    capture_output: bool = False, check: bool = True,
) -> subprocess.CompletedProcess[str]:
    return runner(list(command), check=check, text=True, capture_output=capture_output)


def _systemd_value(value: str) -> str:
    if "\n" in value or "\r" in value:
        raise BootstrapError("Voice environment values must not contain newlines")
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _install_file(source: Path, destination: Path, *, group: str, mode: str, runner: CommandRunner) -> None:
    temporary = destination.with_name(f".{destination.name}.next.{os.getpid()}")
    if temporary.exists() or temporary.is_symlink():
        raise BootstrapError(f"Temporary setup path already exists: {temporary}")
    try:
        _run(
            ["install", "--owner", "root", "--group", group, "--mode", mode, str(source), str(temporary)],
            runner=runner,
        )
        os.replace(temporary, destination)
    finally:
        temporary.unlink(missing_ok=True)


def _write_environment(path: Path, values: dict[str, str], runner: CommandRunner) -> None:
    descriptor, name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.source.", text=True)
    temporary = Path(name)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as file:
            file.write("".join(f"{key}={_systemd_value(value)}\n" for key, value in values.items()))
        _install_file(temporary, path, group="mina", mode="0640", runner=runner)
    finally:
        temporary.unlink(missing_ok=True)


def _disable_service(service_unit: Path, runner: CommandRunner) -> None:
    if not service_unit.exists() and not service_unit.is_symlink():
        raise BootstrapError("mina-voice-input.service is not installed")
    result = _run(["systemctl", "disable", "--now", "mina-voice-input.service"], runner=runner, check=False)
    if result.returncode:
        raise BootstrapError("Unable to leave mina-voice-input.service disabled")
    if not service_unit.is_file() or service_unit.is_symlink():
        raise BootstrapError("Installed mina-voice-input.service is unsafe")


def _ensure_portaudio(runner: CommandRunner) -> None:
    status = _run(
        ["dpkg-query", "-W", "-f=${Status}", "libportaudio2"],
        runner=runner, capture_output=True, check=False,
    )
    if status.returncode == 0 and status.stdout.strip() == "install ok installed":
        return
    _run(["apt-get", "update"], runner=runner)
    _run(["apt-get", "install", "--yes", "--no-install-recommends", "libportaudio2"], runner=runner)


def bootstrap(
    *,
    wake_word_model_source: Path | None,
    central_host: str | None = None,
    central_port: int | None = None,
    central_device_id: str | None = None,
    audio_device_name: str = "Jabra SPEAK 510",
    silence_seconds: int = 3,
    root: Path = Path("/"),
    runner: CommandRunner = subprocess.run,
) -> None:
    root = root.resolve()
    python = _system_path(root, Path("/opt/mina/current/bin/python"))
    unit = _system_path(root, Path("/etc/systemd/system/mina-voice-input.service"))
    model = _system_path(root, DEFAULT_WAKE_WORD_MODEL)
    environment = _system_path(root, DEFAULT_ENV_FILE)
    _disable_service(unit, runner)
    if (
        wake_word_model_source is None or not wake_word_model_source.is_file()
        or wake_word_model_source.is_symlink() or wake_word_model_source.stat().st_size == 0
    ):
        raise BootstrapError("A local `mina` wake-word model is required")
    if not central_host or central_host != central_host.strip():
        raise BootstrapError("MINA_CENTRAL_HOST is required")
    if isinstance(central_port, bool) or not isinstance(central_port, int) or not 1 <= central_port <= 65535:
        raise BootstrapError("MINA_CENTRAL_PORT must be a valid port")
    if not central_device_id or central_device_id != central_device_id.strip():
        raise BootstrapError("MINA_CENTRAL_DEVICE_ID is required")
    if not audio_device_name.strip() or isinstance(silence_seconds, bool) or not 1 <= silence_seconds <= 25:
        raise BootstrapError("Invalid audio device or silence duration")
    values = {
        "MINA_AUDIO_DEVICE_NAME": audio_device_name,
        "MINA_WAKE_WORD_MODEL_PATH": str(model),
        "MINA_CENTRAL_HOST": central_host,
        "MINA_CENTRAL_PORT": str(central_port),
        "MINA_CENTRAL_DEVICE_ID": central_device_id,
        "MINA_SILENCE_SECONDS": str(silence_seconds),
    }
    for value in values.values():
        _systemd_value(value)
    for path in (model.parent, environment.parent):
        _reject_symlink_components(path, root)
    if not python.is_file() or not os.access(python, os.X_OK):
        raise BootstrapError("Mina is not deployed; install a candidate first")

    _run(["id", "-u", "mina"], runner=runner)
    _run(["getent", "group", "mina"], runner=runner)
    _ensure_portaudio(runner)
    _run(
        ["install", "-d", "--owner", "root", "--group", "mina", "--mode", "0750",
         str(model.parent), str(environment.parent)],
        runner=runner,
    )
    pip = [str(python), "-m", "pip", "install", "--disable-pip-version-check", "--no-cache-dir"]
    _run(
        pip + [
            "--index-url", "https://pypi.org/simple", "sounddevice==0.5.6",
            "webrtcvad-wheels==2.0.14.post1", "websockets==15.0.1",
            "onnxruntime>=1.14,<2", "numpy>=1.23,<3", "requests>=2,<3",
            "tqdm>=4,<5", "scipy>=1.3,<2", "scikit-learn>=1,<2",
        ],
        runner=runner,
    )
    _run(pip + ["--no-deps", "openwakeword==0.6.0"], runner=runner)
    _run([str(python), "-c", DOWNLOAD_WAKE_ASSETS], runner=runner)
    _install_file(wake_word_model_source, model, group="mina", mode="0640", runner=runner)
    _run(["runuser", "-u", "mina", "--", str(python), "-c", VALIDATE_WAKE_WORD, str(model)], runner=runner)
    _run(
        ["runuser", "-u", "mina", "--", str(python), "-c", VALIDATE_DEVICES_AND_TRANSPORT,
         audio_device_name, central_host, str(central_port), central_device_id],
        runner=runner,
    )
    _write_environment(environment, values, runner)
    _run(["systemctl", "daemon-reload"], runner=runner)
    _run(["systemctl", "enable", "--now", "mina-voice-input.service"], runner=runner)


def _existing_settings(path: Path) -> dict[str, str]:
    _reject_symlink_components(path, Path("/"))
    if not path.exists():
        return {}
    result: dict[str, str] = {}
    try:
        stat = path.stat()
        if stat.st_uid != 0 or stat.st_mode & 0o027:
            raise BootstrapError("Existing voice configuration is not protected")
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip() or line.lstrip().startswith("#"):
                continue
            parts = shlex.split(line)
            if len(parts) != 1 or "=" not in parts[0]:
                raise ValueError("Invalid environment entry")
            key, value = parts[0].split("=", 1)
            if key not in _SETTINGS:
                continue
            if key in result:
                raise ValueError("Duplicate environment entry")
            result[key] = value
    except (OSError, ValueError, UnicodeError):
        raise BootstrapError("Existing voice configuration is invalid") from None
    return result


def main(argv: Sequence[str] | None = None) -> int:
    if os.name != "posix" or os.geteuid() != 0:
        raise SystemExit("Run this bootstrap as root on the Mina Linux target")
    parser = argparse.ArgumentParser(description="Install Mina's secure satellite voice service")
    parser.add_argument("--wake-word-model", type=Path)
    parser.add_argument("--audio-device")
    parser.add_argument("--central-host")
    parser.add_argument("--central-port")
    parser.add_argument("--central-device-id")
    parser.add_argument("--silence-seconds")
    arguments = parser.parse_args(argv)
    try:
        _disable_service(Path("/etc/systemd/system/mina-voice-input.service"), subprocess.run)
        previous = _existing_settings(Path(str(DEFAULT_ENV_FILE)))

        def setting(argument: str | None, name: str, default: str | None = None) -> str | None:
            return argument if argument is not None else os.environ.get(name, previous.get(name, default))

        port = setting(arguments.central_port, "MINA_CENTRAL_PORT")
        silence = setting(arguments.silence_seconds, "MINA_SILENCE_SECONDS", "3")
        try:
            central_port = int(port) if port is not None else None
            silence_seconds = int(silence) if silence is not None else 3
        except ValueError:
            raise BootstrapError("Port and silence duration must be integers") from None
        model = arguments.wake_word_model or os.environ.get("MINA_WAKE_WORD_MODEL_SOURCE")
        bootstrap(
            wake_word_model_source=Path(model) if model else None,
            central_host=setting(arguments.central_host, "MINA_CENTRAL_HOST"),
            central_port=central_port,
            central_device_id=setting(arguments.central_device_id, "MINA_CENTRAL_DEVICE_ID"),
            audio_device_name=setting(arguments.audio_device, "MINA_AUDIO_DEVICE_NAME", "Jabra SPEAK 510") or "",
            silence_seconds=silence_seconds,
        )
    except BootstrapError as error:
        logger.error("%s", error)
        return 1
    except subprocess.CalledProcessError:
        logger.error("A voice bootstrap prerequisite or authorization check failed")
        return 1
    except OSError:
        logger.error("Unable to complete voice bootstrap")
        return 1
    logger.info("Mina secure satellite voice service is installed and enabled")
    return 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    sys.exit(main())
