"""Local Catalan Piper synthesis with bounded PCM fragments."""

from collections.abc import Iterator
from dataclasses import dataclass
import json
import logging
from pathlib import Path
import sys

import numpy
from onnxruntime.capi.onnxruntime_pybind11_state import (
    Fail,
    InvalidArgument,
    InvalidGraph,
    InvalidProtobuf,
    NoSuchFile,
    RuntimeException,
)
from piper_tts import PiperVoice
import soxr


_PIPER_ERRORS = (
    OSError, RuntimeError, ValueError, Fail, InvalidArgument, InvalidGraph,
    InvalidProtobuf, NoSuchFile, RuntimeException,
)


class SpeechSynthesisError(RuntimeError):
    pass


# Piper logs synthesized text and phonemes when DEBUG is enabled.
class _RedactPiperLog(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.msg = "Piper diagnostic; details omitted"
        record.args = ()
        record.exc_info = None
        record.exc_text = None
        record.stack_info = None
        return True


_REDACT_PIPER_LOG = _RedactPiperLog()


@dataclass(frozen=True)
class SpeechChunk:
    sample_rate: int
    pcm: bytes


class CatalanSpeechSynthesis:
    def __init__(self, model_file: Path) -> None:
        config_file = Path(str(model_file) + ".json")
        if not model_file.is_file() or not config_file.is_file() or sys.byteorder != "little":
            raise SpeechSynthesisError("Local Piper model is unavailable")
        try:
            config = json.loads(config_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            raise SpeechSynthesisError("Invalid local Piper configuration") from None
        if not isinstance(config, dict):
            raise SpeechSynthesisError("Invalid local Piper configuration")
        audio = config.get("audio")
        espeak = config.get("espeak")
        if (
            config.get("phoneme_type") != "espeak"
            or not isinstance(espeak, dict)
            or espeak.get("voice") != "ca"
            or not isinstance(audio, dict)
            or isinstance(audio.get("sample_rate"), bool)
            or not isinstance(audio.get("sample_rate"), int)
            or not 8000 <= audio["sample_rate"] <= 96000
        ):
            raise SpeechSynthesisError("Piper voice must be a Catalan espeak model")
        self._source_rate: int = audio["sample_rate"]
        self.sample_rate = 48000
        for name in ("piper_tts.voice", "piper_tts.phoneme_ids"):
            logging.getLogger(name).addFilter(_REDACT_PIPER_LOG)
        try:
            self._voice = PiperVoice.load(model_file, config_path=config_file)
        except _PIPER_ERRORS:
            raise SpeechSynthesisError("Unable to load local Piper voice") from None

    def synthesize(self, text: str) -> Iterator[SpeechChunk]:
        if not text.strip():
            raise SpeechSynthesisError("Cannot synthesize empty text")
        produced = False
        try:
            resampler = soxr.ResampleStream(self._source_rate, self.sample_rate, 1, dtype="int16")
            for chunk in self._voice.synthesize(text):
                if (
                    chunk.sample_rate != self._source_rate
                    or chunk.sample_width != 2
                    or chunk.sample_channels != 1
                ):
                    raise SpeechSynthesisError("Piper returned an unexpected audio format")
                pcm = chunk.audio_int16_bytes
                if not pcm or len(pcm) % 2:
                    raise SpeechSynthesisError("Piper returned invalid PCM audio")
                converted = resampler.resample_chunk(numpy.frombuffer(pcm, dtype="<i2")).tobytes()
                for offset in range(0, len(converted), 32000):
                    produced = True
                    yield SpeechChunk(self.sample_rate, converted[offset : offset + 32000])
            tail = resampler.resample_chunk(numpy.empty(0, dtype="<i2"), last=True).tobytes()
            for offset in range(0, len(tail), 32000):
                produced = True
                yield SpeechChunk(self.sample_rate, tail[offset : offset + 32000])
        except SpeechSynthesisError:
            raise
        except _PIPER_ERRORS:
            raise SpeechSynthesisError("Piper synthesis failed") from None
        if not produced:
            raise SpeechSynthesisError("Piper returned no audio")
