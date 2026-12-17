from pathlib import Path
from typing import Protocol, Sequence, cast

from mina.audio import SAMPLE_RATE
from mina.voice import VoiceAdapterError


DEFAULT_WHISPER_MODEL_ID = "onnx-community/whisper-small"


class _WhisperFeatures(Protocol):
    def __getitem__(self, name: str) -> object: ...


class _WhisperProcessor(Protocol):
    def __call__(
        self,
        audio: object,
        *,
        sampling_rate: int,
        return_tensors: str,
    ) -> _WhisperFeatures: ...

    def batch_decode(
        self,
        predicted_ids: object,
        *,
        skip_special_tokens: bool,
    ) -> Sequence[str]: ...


class _WhisperModel(Protocol):
    def generate(
        self,
        *,
        input_features: object,
        language: str,
        task: str,
    ) -> object: ...


class OnnxWhisperSpeechRecognition:
    def __init__(
        self,
        model_id: str = DEFAULT_WHISPER_MODEL_ID,
        *,
        cache_dir: Path | None = None,
    ) -> None:
        if not model_id.strip():
            raise ValueError("model_id must not be empty")

        try:
            import numpy
            from optimum.onnxruntime import ORTModelForSpeechSeq2Seq
            from transformers import AutoConfig, AutoProcessor
        except ImportError as error:
            raise VoiceAdapterError(
                "Local Whisper dependencies are missing; install "
                "mina-voice-assistant[voice]"
            ) from error

        model_options: dict[str, object] = {"local_files_only": True}
        if cache_dir is not None:
            model_options["cache_dir"] = str(cache_dir)

        try:
            config = AutoConfig.from_pretrained(model_id, **model_options)
            processor = AutoProcessor.from_pretrained(model_id, **model_options)
            model = ORTModelForSpeechSeq2Seq.from_pretrained(
                model_id,
                config=config,
                subfolder="onnx",
                encoder_file_name="encoder_model_int8.onnx",
                decoder_file_name="decoder_model_int8.onnx",
                decoder_with_past_file_name="decoder_with_past_model_int8.onnx",
                use_merged=False,
                provider="CPUExecutionProvider",
                **model_options,
            )
        except Exception as error:
            raise VoiceAdapterError(
                f"Unable to load local Whisper model {model_id!r}: {error}"
            ) from error

        self._numpy = numpy
        self._processor = cast(_WhisperProcessor, processor)
        self._model = cast(_WhisperModel, model)

    def transcribe(self, audio: bytes, *, language: str) -> str:
        del language
        if not audio:
            raise VoiceAdapterError("Cannot transcribe an empty utterance")
        if len(audio) % 2:
            raise VoiceAdapterError("Audio must contain complete 16-bit PCM samples")

        try:
            samples = self._numpy.frombuffer(audio, dtype="<i2").astype(
                self._numpy.float32
            )
            samples /= 32768.0
            features = self._processor(
                samples,
                sampling_rate=SAMPLE_RATE,
                return_tensors="pt",
            )
            predicted_ids = self._model.generate(
                input_features=features["input_features"],
                language="ca",
                task="transcribe",
            )
            transcripts = self._processor.batch_decode(
                predicted_ids,
                skip_special_tokens=True,
            )
        except Exception as error:
            raise VoiceAdapterError(
                f"Local Whisper inference failed: {error}"
            ) from error

        if not transcripts or not transcripts[0].strip():
            raise VoiceAdapterError("Local Whisper returned an empty transcript")
        return transcripts[0].strip()
