"""Keep display rendering and device I/O away from audio processing."""

from collections.abc import Callable
import logging
from threading import Event, Thread
import time
from typing import Protocol

from PIL import Image

from .voice_display_render import VoiceLensRenderer
from .voice_display_state import DisplayState, VoiceDisplayState


_LOG = logging.getLogger(__name__)


class DisplayBackend(Protocol):
    def show(self, frame: Image.Image) -> None: ...

    def close(self) -> None: ...


class _Renderer(Protocol):
    def render(self, state: DisplayState, level: float, now: float) -> Image.Image: ...


class VoiceDisplayWorker:
    def __init__(
        self, state: VoiceDisplayState, backend: DisplayBackend, *,
        renderer: _Renderer | None = None, fps: float = 24,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if not 0 < fps <= 24:
            raise ValueError("Display frame rate must be between 0 and 24")
        self._state = state
        self._backend = backend
        self._renderer = renderer
        self._interval = 1 / fps
        self._clock = clock
        self._stopping = Event()
        self._closed = Event()
        self._thread = Thread(target=self._run, name="mina-display", daemon=True)

    def start(self) -> None:
        if self._stopping.is_set():
            raise RuntimeError("Display worker has already stopped")
        try:
            self._thread.start()
        except RuntimeError:
            if self._thread.ident is None:
                self._stopping.set()
                self._close_backend()
            raise

    def stop(self, timeout: float = 1.0) -> None:
        self._stopping.set()
        if self._thread.ident is not None:
            self._thread.join(timeout)
            if self._thread.is_alive():
                _LOG.error("Display worker did not stop; device cleanup is pending")
        else:
            self._close_backend()

    def _close_backend(self) -> None:
        if not self._closed.is_set():
            self._closed.set()
            try:
                self._backend.close()
            except Exception as error:
                _LOG.error("Display cleanup failed (%s)", type(error).__name__)

    def _run(self) -> None:
        try:
            renderer = self._renderer if self._renderer is not None else VoiceLensRenderer()
            while not self._stopping.is_set():
                started = self._clock()
                state, level = self._state.snapshot()
                self._backend.show(renderer.render(state, level, started))
                self._stopping.wait(max(0.0, self._interval - (self._clock() - started)))
        except Exception as error:
            _LOG.error("Display worker failed (%s); voice input continues", type(error).__name__)
        finally:
            self._close_backend()
