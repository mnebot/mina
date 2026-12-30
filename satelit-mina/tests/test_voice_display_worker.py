import logging
from threading import Event

from PIL import Image
import pytest

from mina.voice_display_state import DisplayState, VoiceDisplayState
from mina.voice_display_worker import VoiceDisplayWorker


class Renderer:
    def __init__(self):
        self.samples = []
        self.updated = Event()

    def render(self, state, level, now):
        self.samples.append((state, level))
        if state == DisplayState.LISTENING:
            self.updated.set()
        return Image.new("RGB", (32, 32))


class SlowDisplay:
    def __init__(self):
        self.started = Event()
        self.release = Event()
        self.closed = Event()

    def show(self, frame):
        self.started.set()
        assert self.release.wait(3)

    def close(self):
        self.closed.set()


def test_slow_display_uses_latest_value_without_blocking_state_updates():
    state = VoiceDisplayState()
    display = SlowDisplay()
    renderer = Renderer()
    worker = VoiceDisplayWorker(state, display, renderer=renderer)
    worker.start()
    try:
        assert display.started.wait(2)
        state.connected()
        state.listening("old")
        for value in range(1000):
            state.input_level("old", value / 1000)
        state.listening("new")
        state.input_level("new", 0.75)
        state.input_level("old", 1.0)
        assert state.snapshot() == (DisplayState.LISTENING, 0.75)
        assert len(state._input_level) == 1
        display.release.set()
        assert renderer.updated.wait(2)
        assert renderer.samples[-1] == (DisplayState.LISTENING, 0.75)
    finally:
        display.release.set()
        worker.stop()
    assert display.closed.is_set()


def test_failed_display_is_logged_and_cleaned_up(caplog):
    class FailedDisplay:
        def __init__(self):
            self.closed = Event()

        def show(self, frame):
            raise OSError("private device details")

        def close(self):
            self.closed.set()

    backend = FailedDisplay()
    worker = VoiceDisplayWorker(VoiceDisplayState(), backend, renderer=Renderer())
    with caplog.at_level(logging.ERROR):
        worker.start()
        assert backend.closed.wait(2)
        worker.stop()
    assert "Display worker failed (OSError)" in caplog.text
    assert "private device details" not in caplog.text


def test_blocked_display_reports_pending_cleanup(caplog):
    backend = SlowDisplay()
    worker = VoiceDisplayWorker(VoiceDisplayState(), backend, renderer=Renderer())
    worker.start()
    try:
        assert backend.started.wait(2)
        with caplog.at_level(logging.ERROR):
            worker.stop(timeout=0.01)
        assert "device cleanup is pending" in caplog.text
    finally:
        backend.release.set()
        worker.stop()
    assert backend.closed.is_set()


def test_stopping_before_start_closes_the_backend():
    backend = SlowDisplay()
    worker = VoiceDisplayWorker(VoiceDisplayState(), backend, renderer=Renderer())
    worker.stop()
    assert backend.closed.is_set()
    with pytest.raises(RuntimeError, match="already stopped"):
        worker.start()
