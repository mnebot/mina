"""Start the Windows central voice service after administrative network setup."""

import argparse
import asyncio
from functools import partial
import logging
import os
from pathlib import Path
from typing import Sequence

from mina_central import preflight, tailscale
from mina_central.authorization import AuthorizationConfigError
from mina_central.history import EncryptedHistory, HistoryError
from mina_central.listener import serve_voice
from mina_central.ollama import LocalOllama
from mina_central.pipeline import VoicePipeline
from mina_central.stt import CatalanSpeechRecognition, SpeechRecognitionError
from mina_central.tts import CatalanSpeechSynthesis, SpeechSynthesisError
from mina_central.voice_connection import handle_voice_connection


_LOG = logging.getLogger(__name__)


def main(argv: Sequence[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    parser = argparse.ArgumentParser(prog="mina-central-voice")
    parser.add_argument("--address", required=True, help="Local Tailscale address")
    parser.add_argument("--port", required=True, type=int)
    parser.add_argument("--authorized-devices", required=True, type=Path)
    parser.add_argument("--history", required=True, type=Path)
    parser.add_argument(
        "--firewall-confirmed", action="store_true",
        help="Confirm the administrator has verified the required network restrictions",
    )
    arguments = parser.parse_args(argv)
    if not arguments.firewall_confirmed:
        parser.error("verify the Tailscale policy and Windows firewall before confirming network setup")
    if not 1 <= arguments.port <= 65535:
        parser.error("port must be between 1 and 65535")
    errors = preflight.check_prerequisites(dict(os.environ))
    if errors:
        for error in errors:
            _LOG.error("%s", error)
        return 1
    try:
        history = EncryptedHistory(arguments.history)
        history.snapshot()
        recognition = CatalanSpeechRecognition(Path(os.environ["MINA_STT_MODEL_DIR"]))
        synthesis = CatalanSpeechSynthesis(Path(os.environ["MINA_PIPER_MODEL"]))
        model = LocalOllama(os.environ.get("MINA_OLLAMA_MODEL", "catala").strip())
        pipeline = VoicePipeline(recognition, model, synthesis, history)
        handler = partial(handle_voice_connection, pipeline=pipeline)
        asyncio.run(serve_voice(arguments.address, arguments.port, arguments.authorized_devices, handler))
    except KeyboardInterrupt:
        _LOG.info("Central voice service stopped")
    except (
        AuthorizationConfigError, HistoryError, SpeechRecognitionError, SpeechSynthesisError,
        tailscale.TailscaleError, OSError, ValueError,
    ) as error:
        _LOG.error("Central voice service failed (%s)", type(error).__name__)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
