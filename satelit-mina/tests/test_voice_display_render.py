import pytest

from mina.voice_display_render import VoiceLensRenderer, _target
from mina.voice_display_state import DisplayState


class FakeDisplay:
    def __init__(self):
        self.frames = []

    def show(self, frame):
        self.frames.append(frame.copy())


def test_idle_breathes_over_seven_seconds_without_lighting_the_edge():
    renderer = VoiceLensRenderer()
    display = FakeDisplay()
    for now in (1.75, 5.25, 8.75):
        display.show(renderer.render(DisplayState.IDLE, 0, now))

    bright, dim, next_cycle = display.frames
    assert bright.size == (240, 240)
    assert bright.getpixel((120, 120))[2] > dim.getpixel((120, 120))[2]
    assert bright.tobytes() == next_cycle.tobytes()
    assert bright.getpixel((0, 120)) == (4, 8, 18)
    assert bright.getpixel((120, 0)) == (4, 8, 18)
    blues = [bright.getpixel((x, 120))[2] for x in range(10, 230)]
    assert max(abs(left - right) for left, right in zip(blues, blues[1:])) <= 5


def test_error_and_disconnection_pulse_amber_after_a_smooth_transition():
    renderer = VoiceLensRenderer()
    blue = renderer.render(DisplayState.IDLE, 0, 0)
    start = renderer.render(DisplayState.ERROR, 0, 0)
    middle = renderer.render(DisplayState.ERROR, 0, 0.3)
    amber = renderer.render(DisplayState.ERROR, 0, 0.6)
    later = renderer.render(DisplayState.UNAVAILABLE, 0, 2.0)
    stable = renderer.render(DisplayState.UNAVAILABLE, 0, 2.6)

    assert start.tobytes() == blue.tobytes()
    red = [frame.getpixel((120, 120))[0] for frame in (start, middle, amber)]
    assert red[0] < red[1] < red[2]
    assert amber.getpixel((120, 120))[0] > amber.getpixel((120, 120))[2]
    assert stable.getpixel((120, 120))[0] > stable.getpixel((120, 120))[2]
    assert later.tobytes() != stable.tobytes()


def test_thinking_moves_slowly_and_both_voice_states_react_to_level():
    thinking = VoiceLensRenderer()
    first = thinking.render(DisplayState.THINKING, 0, 0)
    second = thinking.render(DisplayState.THINKING, 0, 2)
    assert first.tobytes() != second.tobytes()

    for state in (DisplayState.LISTENING, DisplayState.SPEAKING):
        renderer = VoiceLensRenderer()
        quiet = renderer.render(state, 0, 0)
        loud = renderer.render(state, 1, 2)
        settled = renderer.render(state, 0, 4)
        assert loud.tobytes() != quiet.tobytes()
        assert settled.tobytes() != loud.tobytes()
        assert loud.getpixel((0, 120)) == (4, 8, 18)


def test_motion_matches_the_visual_bounds():
    high = _target(DisplayState.IDLE, 1.75, 0)
    low = _target(DisplayState.IDLE, 5.25, 0)
    assert (low.core, high.core) == pytest.approx((0.92, 1.05))
    assert (low.opacity, high.opacity) == pytest.approx((0.45, 0.65))
    assert _target(DisplayState.LISTENING, 0, 1).core == pytest.approx(1.22)
    assert _target(DisplayState.LISTENING, 0, 1).iris == pytest.approx(1.10)
    for step in range(41):
        thinking = _target(DisplayState.THINKING, step / 10, 0)
        assert abs(thinking.x) <= 0.06
        assert abs(thinking.y) <= 0.06
    speaking = _target(DisplayState.SPEAKING, 0, 1)
    assert speaking.x == speaking.y == 0
    assert 0.85 * speaking.iris <= 0.70


def test_rejects_invalid_values_and_a_backwards_clock():
    renderer = VoiceLensRenderer()
    renderer.render(DisplayState.IDLE, 0, 1)
    with pytest.raises(ValueError):
        renderer.render(DisplayState.IDLE, 0, 0)
    with pytest.raises(ValueError):
        renderer.render(DisplayState.IDLE, float("nan"), 2)
