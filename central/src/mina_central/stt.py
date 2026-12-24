"""Local Catalan speech recognition for completed PCM utterances."""

from pathlib import Path

from faster_whisper import WhisperModel
import numpy

from mina_central.session import MAX_INPUT_BYTES


class SpeechRecognitionError(RuntimeError):
    pass


class CatalanSpeechRecognition:
    def __init__(
        self,
        model_directory: Path,
        *,
        device: str = "cpu",
        compute_type: str = "int8",
        cpu_threads: int = 2,
    ) -> None:
        if not device.strip() or not compute_type.strip() or cpu_threads < 1:
            raise ValueError("Invalid local speech-recognition settings")
        if any(
            not (model_directory / filename).is_file()
            for filename in ("model.bin", "config.json", "tokenizer.json")
        ):
            raise SpeechRecognitionError("Local speech-recognition model is incomplete")
        try:
            self._model = WhisperModel(
                str(model_directory),
                device=device,
                compute_type=compute_type,
                cpu_threads=cpu_threads,
                local_files_only=True,
            )
        except (OSError, RuntimeError, ValueError):
            raise SpeechRecognitionError("Unable to load local speech-recognition model") from None

    def transcribe(self, pcm: bytes) -> str:
        if not pcm or len(pcm) % 2 or len(pcm) > MAX_INPUT_BYTES:
            raise SpeechRecognitionError("Invalid PCM utterance")
        try:
            samples = numpy.frombuffer(pcm, dtype="<i2").astype(numpy.float32)
            samples /= 32768.0
            segments, _ = self._model.transcribe(
                samples, language="ca", beam_size=1, vad_filter=False
            )
            text = " ".join(segment.text.strip() for segment in segments).strip()
        except (OSError, RuntimeError, ValueError):
            raise SpeechRecognitionError("Speech recognition failed") from None
        if not text:
            raise SpeechRecognitionError("Speech recognition returned no text")
        return text
