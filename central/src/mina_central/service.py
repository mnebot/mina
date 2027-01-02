"""Start the Windows central voice service after administrative network setup."""

import argparse
import asyncio
from functools import partial
import json
import logging
import os
from pathlib import Path
from typing import Sequence

from mina_central import preflight, tailscale
from mina_central.authorization import AuthorizationConfigError
from mina_central.listener import (
    serve_lan_benchmark,
    serve_voice,
    validate_lan_benchmark_address,
)
from mina_central.ollama import LocalOllama, parse_keep_alive, validate_options
from mina_central.pipeline import VoicePipeline
from mina_central.stt import CatalanSpeechRecognition, SpeechRecognitionError
from mina_central.tts import CatalanSpeechSynthesis, SpeechSynthesisError
from mina_central.voice_connection import handle_voice_connection


_LOG = logging.getLogger(__name__)


def _load_ollama_options(path: Path) -> dict[str, object]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise ValueError(f"Unable to read Ollama options file {path}: {error}") from None
    return validate_options(payload)


def main(argv: Sequence[str] | None = None) -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s.%(msecs)03d %(levelname)s %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    parser = argparse.ArgumentParser(prog="mina-central-voice")
    parser.add_argument(
        "--mode", choices=("tailscale", "lan-benchmark"), default="tailscale",
        help="Use the authenticated Tailscale transport, or explicitly opt in to isolated LAN benchmarking",
    )
    parser.add_argument("--address", help="Local Tailscale or test-network address")
    parser.add_argument("--port", default=8765, type=int)
    parser.add_argument(
        "--authorized-devices", type=Path, default=Path(r"C:\mina\authorized-devices.json")
    )
    parser.add_argument(
        "--no-thinking", action="store_true",
        help="Disable Ollama thinking for compatible models",
    )
    parser.add_argument(
        "--ollama-keep-alive",
        help="Optional Ollama keep_alive duration string or integer seconds (e.g. 30m, 0, -1)",
    )
    parser.add_argument(
        "--ollama-options", type=Path,
        help="Optional local JSON file containing an Ollama options object",
    )
    parser.add_argument(
        "--stt-model-dir", type=Path,
        help="Override MINA_STT_MODEL_DIR with a local faster-whisper model directory",
    )
    parser.add_argument(
        "--stt-cpu-threads", type=int, default=4,
        help="CPU threads used by local faster-whisper (default: 4)",
    )
    parser.add_argument(
        "--stt-beam-size", type=int, default=1,
        help="Beam size used by local faster-whisper (default: 1)",
    )
    parser.add_argument(
        "--stt-compute-type", default="int8",
        help="CTranslate2 compute type used by local faster-whisper (default: int8)",
    )
    parser.add_argument(
        "--stt-initial-prompt",
        help="Optional Catalan initial prompt for local faster-whisper decoding",
    )
    parser.add_argument(
        "--stt-vad-filter", action="store_true",
        help="Enable Whisper built-in VAD filtering during transcription",
    )
    parser.add_argument(
        "--log-conversation", action="store_true",
        help="Log recognized and generated text, including potentially sensitive content",
    )
    parser.add_argument(
        "--firewall-confirmed", action="store_true",
        help="Legacy confirmation; network restrictions are not checked automatically",
    )
    arguments = parser.parse_args(argv)
    if arguments.log_conversation:
        _LOG.warning("Conversation text logging is enabled; logs may contain sensitive information")
    lan_benchmark = arguments.mode == "lan-benchmark"
    if not 1 <= arguments.port <= 65535:
        parser.error("port must be between 1 and 65535")
    if lan_benchmark:
        if arguments.address is None:
            parser.error("--address is required in LAN benchmark mode")
        try:
            validate_lan_benchmark_address(arguments.address)
        except ValueError as error:
            parser.error(str(error))
        _LOG.warning(
            "LAN benchmark mode is unencrypted and unauthenticated; use only on an isolated test network"
        )
    else:
        _LOG.warning(
            "Windows firewall and Tailscale policy are not checked; verify network restrictions before use"
        )
    if arguments.ollama_keep_alive is not None:
        try:
            keep_alive: str | int | None = parse_keep_alive(arguments.ollama_keep_alive)
        except ValueError as error:
            parser.error(str(error))
    else:
        keep_alive = None
    if arguments.ollama_options is not None:
        try:
            ollama_options: dict[str, object] | None = _load_ollama_options(
                arguments.ollama_options
            )
        except ValueError as error:
            parser.error(str(error))
    else:
        ollama_options = None
    if arguments.stt_cpu_threads < 1:
        parser.error("--stt-cpu-threads must be at least 1")
    if arguments.stt_beam_size < 1:
        parser.error("--stt-beam-size must be at least 1")
    stt_compute_type = arguments.stt_compute_type.strip()
    if not stt_compute_type:
        parser.error("--stt-compute-type must not be empty")
    stt_initial_prompt = (
        arguments.stt_initial_prompt.strip()
        if isinstance(arguments.stt_initial_prompt, str) and arguments.stt_initial_prompt.strip()
        else None
    )
    check_env = dict(os.environ)
    if arguments.stt_model_dir is not None:
        check_env["MINA_STT_MODEL_DIR"] = str(arguments.stt_model_dir)
    errors = preflight.check_prerequisites(
        check_env, require_tailscale=not lan_benchmark
    )
    if errors:
        for error in errors:
            _LOG.error("%s", error)
        return 1
    try:
        if not lan_benchmark and arguments.address is None:
            arguments.address = tailscale.local_ipv4_address()
        stt_model_dir = (
            arguments.stt_model_dir
            if arguments.stt_model_dir is not None
            else Path(check_env["MINA_STT_MODEL_DIR"])
        )
        _LOG.info(
            "STT config cpu_threads=%d beam_size=%d compute_type=%s vad_filter=%s has_prompt=%s",
            arguments.stt_cpu_threads,
            arguments.stt_beam_size,
            stt_compute_type,
            arguments.stt_vad_filter,
            stt_initial_prompt is not None,
        )
        recognition = CatalanSpeechRecognition(
            stt_model_dir,
            compute_type=stt_compute_type,
            cpu_threads=arguments.stt_cpu_threads,
            beam_size=arguments.stt_beam_size,
            initial_prompt=stt_initial_prompt,
            vad_filter=arguments.stt_vad_filter,
        )
        synthesis = CatalanSpeechSynthesis(Path(os.environ["MINA_PIPER_MODEL"]))
        model_kwargs: dict[str, object] = {"disable_thinking": arguments.no_thinking}
        if ollama_options is not None:
            model_kwargs["options"] = ollama_options
        if keep_alive is not None:
            model_kwargs["keep_alive"] = keep_alive
        model = LocalOllama(
            os.environ.get("MINA_OLLAMA_MODEL", "catala").strip(),
            **model_kwargs,
        )
        pipeline = VoicePipeline(
            recognition, model, synthesis,
            log_conversation=arguments.log_conversation,
        )
        handler = partial(handle_voice_connection, pipeline=pipeline)
        if lan_benchmark:
            run_listener = partial(
                serve_lan_benchmark, arguments.address, arguments.port, handler
            )
        else:
            run_listener = partial(
                serve_voice, arguments.address, arguments.port, arguments.authorized_devices, handler
            )
        asyncio.run(run_listener())
    except KeyboardInterrupt:
        _LOG.info("Central voice service stopped")
    except tailscale.TailscaleError as error:
        _LOG.error("Central voice service failed: %s", error)
        return 1
    except (
        AuthorizationConfigError, SpeechRecognitionError, SpeechSynthesisError,
        OSError, ValueError,
    ) as error:
        _LOG.error("Central voice service failed (%s)", type(error).__name__)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
