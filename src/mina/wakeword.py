from pathlib import Path

from mina.voice import VoiceAdapterError


class OpenWakeWordDetector:
    def __init__(
        self,
        model_path: Path,
        *,
        threshold: float = 0.5,
    ) -> None:
        if not 0 < threshold <= 1:
            raise ValueError("threshold must be greater than 0 and at most 1")
        if not model_path.is_file():
            raise VoiceAdapterError(
                f"The required local wake-word model for 'mina' is missing: {model_path}"
            )

        try:
            import numpy
            from openwakeword.model import Model
        except ImportError as error:
            raise VoiceAdapterError(
                "Wake-word dependencies are missing; install mina-voice-assistant[voice]"
            ) from error

        try:
            self._model = Model(
                wakeword_models=[str(model_path)],
                inference_framework="onnx",
            )
        except (OSError, RuntimeError, ValueError) as error:
            raise VoiceAdapterError(
                f"Unable to load the local 'mina' wake-word model: {model_path}"
            ) from error

        self._numpy = numpy
        self._model_name = model_path.stem
        self._threshold = threshold

    def is_detected(self, audio: bytes) -> bool:
        samples = self._numpy.frombuffer(audio, dtype=self._numpy.int16)
        try:
            scores = self._model.predict(
                samples,
                debounce_time=1.0,
                threshold={self._model_name: self._threshold},
            )
        except (RuntimeError, ValueError) as error:
            raise VoiceAdapterError("Local wake-word detection failed") from error

        score = scores.get(self._model_name)
        if score is None:
            raise VoiceAdapterError(
                "Wake-word model did not return its configured model score"
            )
        return score >= self._threshold
