import argparse
import asyncio
import logging
import os
from pathlib import Path
from typing import TYPE_CHECKING, Optional, Sequence

from websockets.asyncio.client import ClientConnection

from mina.audio import AlsaAudioDeviceBackend, AudioDeviceError, JabraAudioCapture, WebRtcVoiceActivityDetector
from mina.lan_benchmark_transport import (
    LanBenchmarkTransportError,
    LanBenchmarkVoiceTransport,
    validate_lan_benchmark_address,
)
from mina.secure_transport import SecureTransportError, SecureVoiceTransport
from mina.voice import VoiceAdapterError
from mina.voice_capture import PostWakeCapture, VoiceCaptureError
from mina.voice_client import SatelliteVoiceClient, SatelliteVoiceError
from mina.voice_display_state import VoiceDisplayState
from mina.voice_playback import AudioPlaybackError, JabraAudioPlayback
from mina.wakeword import OpenWakeWordDetector

if TYPE_CHECKING:
    from mina.voice_display_worker import VoiceDisplayWorker


logger = logging.getLogger(__name__)


def _parse_arguments(argv: Optional[Sequence[str]]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="mina-voice-input")
    parser.add_argument(
        "--audio-device", default=os.environ.get("MINA_AUDIO_DEVICE_NAME", "Jabra SPEAK 510")
    )
    parser.add_argument(
        "--wake-word-model", type=Path,
        default=os.environ.get("MINA_WAKE_WORD_MODEL_PATH", "/opt/mina/models/mina.onnx"),
    )
    parser.add_argument("--central-host")
    parser.add_argument("--central-port", type=int, default=os.environ.get("MINA_CENTRAL_PORT", "8765"))
    parser.add_argument("--central-device-id", default=os.environ.get("MINA_CENTRAL_DEVICE_ID"))
    parser.add_argument(
        "--transport-mode", choices=("tailscale", "lan-benchmark"),
        help="Use authenticated Tailscale transport or isolated LAN benchmarking",
    )
    parser.add_argument(
        "--silence-seconds", type=int, default=os.environ.get("MINA_SILENCE_SECONDS", "1")
    )
    parser.add_argument("--display", action=argparse.BooleanOptionalAction, default=None)
    for option, env, default in (
        ("spi-bus", "MINA_DISPLAY_SPI_BUS", "0"),
        ("spi-device", "MINA_DISPLAY_SPI_DEVICE", "0"),
        ("dc", "MINA_DISPLAY_DC", "25"),
        ("reset", "MINA_DISPLAY_RESET", "27"),
        ("backlight", "MINA_DISPLAY_BACKLIGHT", "18"),
        ("baudrate", "MINA_DISPLAY_BAUDRATE", "32000000"),
    ):
        parser.add_argument(f"--display-{option}", default=os.environ.get(env, default))
    arguments = parser.parse_args(argv)
    if arguments.transport_mode is None:
        arguments.transport_mode = (
            "lan-benchmark"
            if arguments.central_host is not None and arguments.central_device_id is None
            else "tailscale"
        )
    if arguments.central_host is None:
        arguments.central_host = os.environ.get("MINA_CENTRAL_HOST")
    _validate_arguments(parser, arguments)
    return arguments


def _validate_arguments(parser: argparse.ArgumentParser, arguments: argparse.Namespace) -> None:
    if arguments.wake_word_model is None:
        parser.error("set --wake-word-model or MINA_WAKE_WORD_MODEL_PATH")
    if not arguments.central_host or arguments.central_host != arguments.central_host.strip():
        parser.error("set --central-host or MINA_CENTRAL_HOST")
    if arguments.central_port is None or not 1 <= arguments.central_port <= 65535:
        parser.error("set --central-port or MINA_CENTRAL_PORT to a valid port")
    lan_benchmark = arguments.transport_mode == "lan-benchmark"
    if not lan_benchmark and (
        not arguments.central_device_id
        or arguments.central_device_id != arguments.central_device_id.strip()
    ):
        parser.error("set --central-device-id or MINA_CENTRAL_DEVICE_ID")
    if lan_benchmark:
        try:
            validate_lan_benchmark_address(arguments.central_host)
        except ValueError as error:
            parser.error(str(error))
    if not 1 <= arguments.silence_seconds <= 25:
        parser.error("silence duration must be between 1 and 25 seconds")


def _display_integer(value: str, option: str) -> int:
    try:
        return int(value)
    except ValueError:
        raise ValueError(f"{option} must be an integer") from None


async def _handle_connection(
    client: SatelliteVoiceClient, websocket: ClientConnection, *, lan_benchmark: bool,
    display: VoiceDisplayState | None = None,
) -> None:
    if display is not None:
        display.connected()
    try:
        await client.run(websocket)
    except SatelliteVoiceError:
        if lan_benchmark:
            raise LanBenchmarkTransportError("LAN benchmark voice connection failed") from None
        raise SecureTransportError("Central voice connection failed") from None
    finally:
        if display is not None:
            display.disconnected()


def _start_display(
    arguments: argparse.Namespace,
) -> tuple[VoiceDisplayState | None, "VoiceDisplayWorker | None"]:
    configured_display = os.environ.get("MINA_DISPLAY_ENABLED", "0")
    if arguments.display is not None:
        configured_display = "1" if arguments.display else "0"
    if configured_display not in ("0", "1"):
        logger.error("Invalid MINA_DISPLAY_ENABLED; display disabled")
    if configured_display != "1":
        return None, None
    try:
        from mina.voice_display_gc9a01 import GC9A01Backend, GC9A01Config
        from mina.voice_display_worker import VoiceDisplayWorker

        config = GC9A01Config(
            bus=_display_integer(arguments.display_spi_bus, "Display SPI bus"),
            device=_display_integer(arguments.display_spi_device, "Display SPI device"),
            dc=_display_integer(arguments.display_dc, "Display DC pin"),
            reset=_display_integer(arguments.display_reset, "Display reset pin"),
            backlight=_display_integer(arguments.display_backlight, "Display backlight pin"),
            baudrate=_display_integer(arguments.display_baudrate, "Display SPI speed"),
        )
        display = VoiceDisplayState()
        display_worker = VoiceDisplayWorker(display, GC9A01Backend(config))
        display_worker.start()
        return display, display_worker
    except ValueError as error:
        logger.error("Invalid display configuration: %s; voice input continues", error)
    except (ImportError, OSError, RuntimeError) as error:
        logger.error("Unable to start display (%s); voice input continues", type(error).__name__)
    return None, None


def main(argv: Optional[Sequence[str]] = None) -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s.%(msecs)03d %(levelname)s %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    arguments = _parse_arguments(argv)
    lan_benchmark = arguments.transport_mode == "lan-benchmark"
    if lan_benchmark:
        logger.warning(
            "LAN benchmark mode is unencrypted and unauthenticated; use only on an isolated test network"
        )

    display, display_worker = _start_display(arguments)

    try:
        wake_word = OpenWakeWordDetector(arguments.wake_word_model)
        vad = WebRtcVoiceActivityDetector()
        player = JabraAudioPlayback(device_name=arguments.audio_device)
        audio = JabraAudioCapture(
            AlsaAudioDeviceBackend(), device_name=arguments.audio_device, vad=vad
        )
        capture = PostWakeCapture(wake_word, vad, silence_seconds=arguments.silence_seconds)
        client = SatelliteVoiceClient(audio, capture, player, display=display)
        if lan_benchmark:
            transport = LanBenchmarkVoiceTransport(arguments.central_host, arguments.central_port)
        else:
            transport = SecureVoiceTransport(
                arguments.central_host, arguments.central_port, arguments.central_device_id
            )
    except (AudioDeviceError, AudioPlaybackError, VoiceAdapterError, ValueError) as error:
        logger.error("Unable to start Mina voice input: %s", error)
        if display_worker is not None:
            display_worker.stop()
        return 1

    async def connected(websocket: ClientConnection) -> None:
        await _handle_connection(client, websocket, lan_benchmark=lan_benchmark, display=display)

    if lan_benchmark:
        logger.info("Mina voice input is waiting for the LAN benchmark central")
    else:
        logger.info("Mina voice input is waiting for the authorized central")
    exit_code = 0
    try:
        asyncio.run(transport.run(connected))
    except KeyboardInterrupt:
        logger.info("Mina voice input stopped")
    except (AudioDeviceError, AudioPlaybackError, VoiceAdapterError, VoiceCaptureError) as error:
        logger.error("Mina voice input failed: %s", error)
        exit_code = 1
    finally:
        if display_worker is not None:
            display_worker.stop()
        try:
            audio.close()
        except AudioDeviceError:
            logger.error("Unable to close Mina audio input")
            exit_code = 1
    return exit_code
