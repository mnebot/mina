"""Local Catalan speech recognition for completed PCM utterances."""

from pathlib import Path

from faster_whisper import WhisperModel
import numpy

from mina_central.session import MAX_INPUT_BYTES


_DEFAULT_VAD_PARAMETERS: dict[str, int | float] = {
    "min_silence_duration_ms": 400,
    "speech_pad_ms": 150,
}


class SpeechRecognitionError(RuntimeError):
    pass


class CatalanSpeechRecognition:
    def __init__(
        self,
        model_directory: Path,
        *,
        device: str = "cpu",
        compute_type: str = "int8",
        cpu_threads: int = 4,
        num_workers: int = 1,
        beam_size: int = 1,
        best_of: int = 1,
        condition_on_previous_text: bool = False,
        without_timestamps: bool = True,
        initial_prompt: str | None = None,
        vad_filter: bool = False,
        vad_parameters: dict[str, int | float] | None = None,
    ) -> None:
        if (
            not device.strip()
            or not compute_type.strip()
            or isinstance(cpu_threads, bool)
            or cpu_threads < 1
            or isinstance(num_workers, bool)
            or num_workers < 1
            or isinstance(beam_size, bool)
            or beam_size < 1
            or isinstance(best_of, bool)
            or best_of < 1
        ):
            raise ValueError("Invalid local speech-recognition settings")
        if any(
            not (model_directory / filename).is_file()
            for filename in ("model.bin", "config.json", "tokenizer.json")
        ):
            raise SpeechRecognitionError("Local speech-recognition model is incomplete")
        normalized_prompt = (
            initial_prompt.strip()
            if isinstance(initial_prompt, str) and initial_prompt.strip()
            else None
        )
        self._beam_size = beam_size
        self._best_of = best_of
        self._condition_on_previous_text = condition_on_previous_text
        self._without_timestamps = without_timestamps
        self._initial_prompt = normalized_prompt
        self._vad_filter = vad_filter
        self._vad_parameters = (
            dict(vad_parameters)
            if vad_parameters is not None
            else (dict(_DEFAULT_VAD_PARAMETERS) if vad_filter else None)
        )
        try:
            self._model = WhisperModel(
                str(model_directory),
                device=device,
                compute_type=compute_type,
                cpu_threads=cpu_threads,
                num_workers=num_workers,
                local_files_only=True,
            )
        except (OSError, RuntimeError, ValueError):
            raise SpeechRecognitionError("Unable to load local speech-recognition model") from None

    def transcribe(self, pcm: bytes) -> str:
        if not pcm or len(pcm) % 2 or len(pcm) > MAX_INPUT_BYTES:
            raise SpeechRecognitionError("Invalid PCM utterance")
        options: dict[str, object] = {
            "language": "ca",
            "beam_size": self._beam_size,
            "best_of": self._best_of,
            "condition_on_previous_text": self._condition_on_previous_text,
            "without_timestamps": self._without_timestamps,
            "vad_filter": self._vad_filter,
        }
        if self._initial_prompt is not None:
            options["initial_prompt"] = self._initial_prompt
        if self._vad_filter and self._vad_parameters is not None:
            options["vad_parameters"] = self._vad_parameters
        try:
            samples = numpy.frombuffer(pcm, dtype="<i2").astype(numpy.float32)
            samples /= 32768.0
            segments, _ = self._model.transcribe(samples, **options)
            text = " ".join(segment.text.strip() for segment in segments).strip()
        except (OSError, RuntimeError, ValueError):
            raise SpeechRecognitionError("Speech recognition failed") from None
        if not text:
            raise SpeechRecognitionError("Speech recognition returned no text")
        return text
