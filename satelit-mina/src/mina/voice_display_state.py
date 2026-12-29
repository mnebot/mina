"""Track the local visual state of the satellite voice interaction."""

from collections.abc import Callable
from collections import deque
from enum import Enum
from threading import Lock
import time


class DisplayState(Enum):
    UNAVAILABLE = "unavailable"
    IDLE = "idle"
    LISTENING = "listening"
    THINKING = "thinking"
    SPEAKING = "speaking"
    ERROR = "error"


class VoiceDisplayState:
    def __init__(
        self, *, clock: Callable[[], float] = time.monotonic, error_seconds: float = 2.0
    ) -> None:
        if error_seconds <= 0:
            raise ValueError("Display error duration must be positive")
        self._clock = clock
        self._error_seconds = error_seconds
        self._lock = Lock()
        self._state = DisplayState.UNAVAILABLE
        self._interaction: str | None = None
        self._error_until: float | None = None
        self._input_level: deque[float] = deque([0.0], maxlen=1)
        self._output_level: deque[float] = deque([0.0], maxlen=1)

    @property
    def state(self) -> DisplayState:
        return self.snapshot()[0]

    def snapshot(self) -> tuple[DisplayState, float]:
        with self._lock:
            if self._error_until is not None and self._clock() >= self._error_until:
                self._error_until = None
                self._state = DisplayState.IDLE
            if self._state == DisplayState.LISTENING:
                return self._state, self._input_level[-1]
            elif self._state == DisplayState.SPEAKING:
                return self._state, self._output_level[-1]
            return self._state, 0.0

    def input_level(self, interaction_id: str, level: float) -> None:
        with self._lock:
            if self._interaction == interaction_id:
                self._input_level.append(level)

    def output_level_sink(self, interaction_id: str) -> Callable[[float], None]:
        with self._lock:
            if self._interaction != interaction_id:
                return deque([0.0], maxlen=1).append
            return self._output_level.append

    def connected(self) -> None:
        with self._lock:
            self._interaction = None
            self._error_until = None
            self._state = DisplayState.IDLE

    def disconnected(self) -> None:
        with self._lock:
            self._interaction = None
            self._error_until = None
            self._state = DisplayState.UNAVAILABLE

    def listening(self, interaction_id: str) -> None:
        with self._lock:
            if self._state == DisplayState.UNAVAILABLE:
                return
            self._interaction = interaction_id
            self._input_level = deque([0.0], maxlen=1)
            self._output_level = deque([0.0], maxlen=1)
            self._error_until = None
            self._state = DisplayState.LISTENING

    def thinking(self, interaction_id: str) -> None:
        self._advance(interaction_id, DisplayState.LISTENING, DisplayState.THINKING)

    def speaking(self, interaction_id: str) -> None:
        self._advance(interaction_id, DisplayState.THINKING, DisplayState.SPEAKING)

    def finished(self, interaction_id: str) -> None:
        with self._lock:
            if self._interaction == interaction_id and self._state in (
                DisplayState.THINKING, DisplayState.SPEAKING
            ):
                self._interaction = None
                self._state = DisplayState.IDLE

    def failed(self, interaction_id: str) -> None:
        with self._lock:
            if self._interaction == interaction_id:
                self._interaction = None
                self._error_until = self._clock() + self._error_seconds
                self._state = DisplayState.ERROR

    def _advance(self, interaction_id: str, expected: DisplayState, target: DisplayState) -> None:
        with self._lock:
            if self._interaction == interaction_id and self._state == expected:
                self._state = target
