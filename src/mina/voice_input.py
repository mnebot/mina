import argparse
import logging
import os
from pathlib import Path
from typing import Optional, Sequence

from mina.audio import (
    AlsaAudioDeviceBackend,
    AudioDeviceError,
    JabraAudioCapture,
    WebRtcVoiceActivityDetector,
)
from mina.service import DEFAULT_SOCKET_PATH
from mina.transcription import MinaServiceTextInput, VoiceTranscriptionRuntime
from mina.voice import VoiceAdapterError
from mina.wakeword import OpenWakeWordDetector
from mina.whisper import DEFAULT_WHISPER_MODEL_ID, FasterWhisperSpeechRecognition


logger = logging.getLogger(__name__)


def main(argv: Optional[Sequence[str]] = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    parser = argparse.ArgumentParser(prog="mina-voice-input")
    parser.add_argument(
        "--audio-device",
        default=os.environ.get("MINA_AUDIO_DEVICE_NAME", "Jabra SPEAK 510"),
        help="Jabra input device name",
    )
    parser.add_argument(
        "--wake-word-model",
        type=Path,
        default=os.environ.get("MINA_WAKE_WORD_MODEL_PATH"),
        help="path to a local ONNX model for the wake phrase 'mina'",
    )
    parser.add_argument(
        "--whisper-model-id",
        default=os.environ.get("MINA_WHISPER_MODEL_ID", DEFAULT_WHISPER_MODEL_ID),
        help="local Hugging Face model identifier for Catalan Whisper",
    )
    parser.add_argument(
        "--whisper-cache-dir",
        type=Path,
        default=os.environ.get("MINA_WHISPER_MODEL_CACHE"),
        help="Hugging Face model cache directory",
    )
    parser.add_argument(
        "--socket-path",
        type=Path,
        default=os.environ.get("MINA_SOCKET_PATH", str(DEFAULT_SOCKET_PATH)),
        help="Mina text service Unix socket",
    )
    arguments = parser.parse_args(argv)

    if arguments.wake_word_model is None:
        parser.error(
            "set --wake-word-model or MINA_WAKE_WORD_MODEL_PATH to a local mina model"
        )
    try:
        wake_word = OpenWakeWordDetector(arguments.wake_word_model)
        speech_recognition = FasterWhisperSpeechRecognition(
            arguments.whisper_model_id,
            cache_dir=arguments.whisper_cache_dir,
        )
        audio = JabraAudioCapture(
            AlsaAudioDeviceBackend(),
            device_name=arguments.audio_device,
            vad=WebRtcVoiceActivityDetector(),
        )
        runtime = VoiceTranscriptionRuntime(
            audio,
            wake_word,
            speech_recognition,
            MinaServiceTextInput(arguments.socket_path),
            language="auto",
            silence_duration_seconds=3,
        )
    except (AudioDeviceError, VoiceAdapterError, ValueError) as error:
        logger.error("Unable to start Mina voice input: %s", error)
        return 1

    logger.info("Mina voice input is listening for 'mina'")
    exit_code = 0
    try:
        while True:
            runtime.process_once()
    except KeyboardInterrupt:
        logger.info("Mina voice input stopped")
    except (AudioDeviceError, VoiceAdapterError) as error:
        logger.error("Mina voice input failed: %s", error)
        exit_code = 1
    finally:
        try:
            runtime.close()
        except AudioDeviceError as error:
            logger.error("Unable to close Mina audio input: %s", error)
            exit_code = 1

    return exit_code
