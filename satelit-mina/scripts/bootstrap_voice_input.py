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
DISPLAY_DROPIN = PurePosixPath(
    "/etc/systemd/system/mina-voice-input.service.d/50-mina-display.conf"
)
_DISPLAY_DEFAULTS = {
    "MINA_DISPLAY_SPI_BUS": "0",
    "MINA_DISPLAY_SPI_DEVICE": "0",
    "MINA_DISPLAY_DC": "25",
    "MINA_DISPLAY_RESET": "27",
    "MINA_DISPLAY_BACKLIGHT": "18",
    "MINA_DISPLAY_BAUDRATE": "32000000",
}
_DISPLAY_DROPIN = "# Managed by Mina voice bootstrap\n[Service]\nSupplementaryGroups=spi gpio\n"
_DISPLAY_PACKAGES = [
    "Pillow==12.3.0", "adafruit-circuitpython-rgb-display==3.14.6",
    "Adafruit-Blinka==10.6.0", "adafruit-circuitpython-busdevice==5.2.17",
    "Adafruit-PlatformDetect==3.91.0", "Adafruit-PureIO==1.1.13",
    "binho-host-adapter==0.1.6", "pyftdi==0.57.2", "packaging==26.4",
    "adafruit-circuitpython-typing==1.13.0", "sysv_ipc==1.2.0",
    "pyserial==3.5", "pyusb==1.3.1", "adafruit-circuitpython-requests==4.1.19",
    "typing_extensions==4.16.0", "Adafruit-Circuitpython-ConnectionManager==3.1.8",
    "gpiod==2.6.0", "spidev==3.8",
]
_SETTINGS = {
    "MINA_AUDIO_DEVICE_NAME", "MINA_WAKE_WORD_MODEL_PATH", "MINA_CENTRAL_HOST",
    "MINA_CENTRAL_PORT", "MINA_CENTRAL_DEVICE_ID", "MINA_SILENCE_SECONDS",
    "MINA_DISPLAY_ENABLED", *_DISPLAY_DEFAULTS,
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


def _display_configuration(values: dict[str, str]) -> bool:
    try:
        numbers = {name: int(values[name]) for name in _DISPLAY_DEFAULTS}
    except (ValueError, KeyError):
        return False
    pins = [numbers[name] for name in ("MINA_DISPLAY_DC", "MINA_DISPLAY_RESET", "MINA_DISPLAY_BACKLIGHT")]
    return (
        all(value >= 0 for value in numbers.values())
        and len(set(pins)) == 3
        and 1 <= numbers["MINA_DISPLAY_BAUDRATE"] <= 32_000_000
    )


def _configure_display_groups(root: Path, enabled: bool, runner: CommandRunner) -> None:
    dropin = _system_path(root, DISPLAY_DROPIN)
    _reject_symlink_components(dropin, root)
    if dropin.exists():
        if not dropin.is_file() or dropin.read_text(encoding="utf-8") != _DISPLAY_DROPIN:
            raise BootstrapError("Display service drop-in is not managed by Mina")
    if enabled:
        for group in ("spi", "gpio"):
            result = _run(["getent", "group", group], runner=runner, check=False)
            if result.returncode:
                logger.error("Required display group %s is unavailable", group)
                raise BootstrapError(f"Display group {group} is unavailable")
        _run(
            ["install", "-d", "--owner", "root", "--group", "root", "--mode", "0755", str(dropin.parent)],
            runner=runner,
        )
        descriptor, name = tempfile.mkstemp(dir=dropin.parent, prefix=".mina-display.", text=True)
        source = Path(name)
        try:
            with os.fdopen(descriptor, "w", encoding="utf-8") as file:
                file.write(_DISPLAY_DROPIN)
            _install_file(source, dropin, group="root", mode="0644", runner=runner)
        finally:
            source.unlink(missing_ok=True)
    elif dropin.exists():
        dropin.unlink()


def _install_display(pip: list[str], runner: CommandRunner) -> None:
    missing = []
    for package in ("build-essential", "python3-dev"):
        status = _run(
            ["dpkg-query", "-W", "-f=${Status}", package],
            runner=runner, capture_output=True, check=False,
        )
        if status.returncode or status.stdout.strip() != "install ok installed":
            missing.append(package)
    if missing:
        _run(["apt-get", "update"], runner=runner)
        _run(["apt-get", "install", "--yes", "--no-install-recommends", *missing], runner=runner)
    _run(pip + ["--index-url", "https://pypi.org/simple", *_DISPLAY_PACKAGES], runner=runner)


def _validate_voice_settings(
    central_host: str | None, central_port: int | None, central_device_id: str | None,
    audio_device_name: str, silence_seconds: int,
) -> tuple[str, int, str]:
    if not central_host or central_host != central_host.strip():
        raise BootstrapError("MINA_CENTRAL_HOST is required")
    if isinstance(central_port, bool) or not isinstance(central_port, int) or not 1 <= central_port <= 65535:
        raise BootstrapError("MINA_CENTRAL_PORT must be a valid port")
    if not central_device_id or central_device_id != central_device_id.strip():
        raise BootstrapError("MINA_CENTRAL_DEVICE_ID is required")
    if not audio_device_name.strip() or isinstance(silence_seconds, bool) or not 1 <= silence_seconds <= 25:
        raise BootstrapError("Invalid audio device or silence duration")
    return central_host, central_port, central_device_id


def _display_values(
    display_options: dict[str, str] | None, display_enabled: bool,
) -> tuple[dict[str, str], bool]:
    values = dict(_DISPLAY_DEFAULTS)
    if display_options is not None:
        for name in _DISPLAY_DEFAULTS:
            if name in display_options:
                values[name] = display_options[name]
    if not _display_configuration(values):
        logger.error("Invalid display configuration; display disabled")
        return dict(_DISPLAY_DEFAULTS), False
    return {name: str(int(value)) for name, value in values.items()}, display_enabled


def bootstrap(
    *,
    wake_word_model_source: Path | None,
    central_host: str | None = None,
    central_port: int | None = None,
    central_device_id: str | None = None,
    audio_device_name: str = "Jabra SPEAK 510",
    silence_seconds: int = 1,
    display_enabled: bool = False,
    display_options: dict[str, str] | None = None,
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
    central_host, central_port, central_device_id = _validate_voice_settings(
        central_host, central_port, central_device_id, audio_device_name, silence_seconds,
    )
    values = {
        "MINA_AUDIO_DEVICE_NAME": audio_device_name,
        "MINA_WAKE_WORD_MODEL_PATH": str(model),
        "MINA_CENTRAL_HOST": central_host,
        "MINA_CENTRAL_PORT": str(central_port),
        "MINA_CENTRAL_DEVICE_ID": central_device_id,
        "MINA_SILENCE_SECONDS": str(silence_seconds),
    }
    display_values, display_enabled = _display_values(display_options, display_enabled)
    values.update(display_values)
    values["MINA_DISPLAY_ENABLED"] = "1" if display_enabled else "0"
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
    try:
        if display_enabled:
            _install_display(pip, runner)
        _configure_display_groups(root, display_enabled, runner)
    except (BootstrapError, OSError, UnicodeError, subprocess.CalledProcessError) as error:
        logger.error("Unable to configure display (%s); voice input continues", type(error).__name__)
        try:
            _configure_display_groups(root, False, runner)
        except (BootstrapError, OSError, UnicodeError, subprocess.CalledProcessError) as cleanup_error:
            logger.error("Unable to remove display service access (%s)", type(cleanup_error).__name__)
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


def _display_enabled(argument: bool | None, configured: str | None) -> bool:
    if argument is not None:
        configured = "1" if argument else "0"
    if configured not in ("0", "1"):
        logger.error("Invalid MINA_DISPLAY_ENABLED; display disabled")
        return False
    return configured == "1"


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
    parser.add_argument("--display", action=argparse.BooleanOptionalAction, default=None)
    for name in _DISPLAY_DEFAULTS:
        parser.add_argument("--" + name.lower().replace("mina_", "").replace("_", "-"))
    arguments = parser.parse_args(argv)
    try:
        _disable_service(Path("/etc/systemd/system/mina-voice-input.service"), subprocess.run)
        previous = _existing_settings(Path(str(DEFAULT_ENV_FILE)))

        def setting(argument: str | None, name: str, default: str | None = None) -> str | None:
            return argument if argument is not None else os.environ.get(name, previous.get(name, default))

        port = setting(arguments.central_port, "MINA_CENTRAL_PORT")
        silence = setting(arguments.silence_seconds, "MINA_SILENCE_SECONDS", "1")
        display_enabled = _display_enabled(arguments.display, setting(None, "MINA_DISPLAY_ENABLED", "0"))
        display_options = {
            name: setting(getattr(arguments, name.lower().replace("mina_", "")), name, default) or ""
            for name, default in _DISPLAY_DEFAULTS.items()
        }
        try:
            central_port = int(port) if port is not None else None
            silence_seconds = int(silence) if silence is not None else 1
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
            display_enabled=display_enabled,
            display_options=display_options,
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
