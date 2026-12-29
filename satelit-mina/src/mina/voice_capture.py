"""Incrementally detect a wake word and delimit post-wake PCM."""

from dataclasses import dataclass
from typing import Protocol

from mina.audio import SAMPLE_RATE, SAMPLE_WIDTH, VAD_FRAME_SAMPLES, WAKE_WORD_FRAME_SAMPLES


class WakeDetector(Protocol):
    def is_detected(self, audio: bytes) -> bool: ...


class ActivityDetector(Protocol):
    def is_speech(self, audio: bytes) -> bool: ...


class VoiceCaptureError(RuntimeError):
    pass


@dataclass(frozen=True)
class CaptureEvent:
    kind: str
    pcm: bytes = b""


class PostWakeCapture:
    def __init__(
        self,
        wake_word: WakeDetector,
        vad: ActivityDetector,
        *,
        silence_seconds: int = 1,
        max_seconds: int = 25,
    ) -> None:
        if not 1 <= silence_seconds <= max_seconds <= 25:
            raise ValueError("Invalid voice capture duration")
        self._wake_word = wake_word
        self._vad = vad
        self._silence_frames = silence_seconds * SAMPLE_RATE
        self._max_frames = max_seconds * SAMPLE_RATE
        self._capturing = False
        self._speech = False
        self._captured = 0
        self._silence = 0

    def reset(self) -> None:
        self._capturing = False
        self._speech = False
        self._captured = 0
        self._silence = 0

    def process(self, frame: bytes) -> list[CaptureEvent]:
        if len(frame) != WAKE_WORD_FRAME_SAMPLES * SAMPLE_WIDTH:
            raise VoiceCaptureError("Invalid microphone PCM frame")
        if not self._capturing:
            return self._detect_wake(frame)

        result = bytearray()
        finished = False
        for offset in range(0, len(frame), VAD_FRAME_SAMPLES * SAMPLE_WIDTH):
            part = frame[offset : offset + VAD_FRAME_SAMPLES * SAMPLE_WIDTH]
            self._captured += VAD_FRAME_SAMPLES
            if self._vad.is_speech(part):
                self._speech = True
                self._silence = 0
            elif self._speech:
                self._silence += VAD_FRAME_SAMPLES
            if self._speech:
                result.extend(part)
            if self._silence >= self._silence_frames or self._captured >= self._max_frames:
                finished = True
                break

        events = [CaptureEvent("audio", bytes(result))] if result else []
        if finished:
            events.append(CaptureEvent("end" if self._speech else "empty"))
            self.reset()
        return events

    def _detect_wake(self, frame: bytes) -> list[CaptureEvent]:
        if not self._wake_word.is_detected(frame):
            return []
        self._capturing = True
        return [CaptureEvent("start")]
