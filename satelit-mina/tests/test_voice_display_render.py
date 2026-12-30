import hashlib
import math

from PIL import ImageChops, ImageStat
import pytest

from mina.voice_display_render import VoiceLensRenderer, _target
from mina.voice_display_state import DisplayState


class FakeDisplay:
    def __init__(self):
        self.frames = []

    def show(self, frame):
        self.frames.append(frame.copy())


@pytest.mark.parametrize("now", [0.0, 1.0, 2.0, 3.0])
def test_thinking_has_multiple_visible_orbiting_lights_inside_the_lens(now):
    frame = VoiceLensRenderer().render(DisplayState.THINKING, 0, now)
    idle = VoiceLensRenderer().render(DisplayState.IDLE, 0, now)
    for offset in range(3):
        angle = math.tau * (now / 4 + offset / 3)
        x = round(120 + 43 * math.cos(angle))
        y = round(120 + 32 * math.sin(angle))
        assert frame.getpixel((x, y))[2] > idle.getpixel((x, y))[2] + 35
    for point in ((0, 120), (239, 120), (120, 0), (120, 239)):
        assert frame.getpixel(point) == (4, 8, 18)


def _speaking_frames(level):
    renderer = VoiceLensRenderer()
    return [renderer.render(DisplayState.SPEAKING, level, step / 24) for step in range(72)]


def _point_radius(frame):
    return sum(frame.getpixel((x, 120))[2] > 170 for x in range(120, 240))


@pytest.mark.parametrize("level", [0, 0.1, 1])
def test_speaking_is_a_single_soft_point_without_rings(level):
    for frame in _speaking_frames(level)[::6]:
        blues = [frame.getpixel((x, 120))[2] for x in range(120, 220)]
        assert blues[0] > 170
        assert all(outer <= inner + 2 for inner, outer in zip(blues, blues[1:]))
        assert max(inner - outer for inner, outer in zip(blues, blues[1:])) < 25


def test_speaking_point_widens_with_speech_and_keeps_breathing_in_silence():
    quiet = [_point_radius(frame) for frame in _speaking_frames(0)[24:]]
    speech = [_point_radius(frame) for frame in _speaking_frames(0.1)[24:]]

    assert max(quiet) - min(quiet) >= 4
    assert min(speech) >= 1.4 * max(quiet)
    assert max(_point_radius(frame) for frame in _speaking_frames(1)) <= 84


def test_speaking_point_changes_size_gently_when_speech_starts_and_stops():
    renderer = VoiceLensRenderer()
    radii = [
        _point_radius(renderer.render(DisplayState.SPEAKING, (step // 6) % 2, step / 24))
        for step in range(72)
    ]

    assert max(radii) - min(radii) >= 15
    assert max(abs(left - right) for left, right in zip(radii, radii[1:])) <= 10


def test_speaking_settles_after_loud_output():
    renderer = VoiceLensRenderer()
    renderer.render(DisplayState.SPEAKING, 0, 0)
    renderer.render(DisplayState.SPEAKING, 1, 2)
    settled = renderer.render(DisplayState.SPEAKING, 0, 6)
    fresh = VoiceLensRenderer().render(DisplayState.SPEAKING, 0, 6)

    assert max(ImageStat.Stat(ImageChops.difference(settled, fresh)).mean) < 0.5


@pytest.mark.parametrize(
    ("source", "target"),
    [
        (DisplayState.IDLE, DisplayState.THINKING),
        (DisplayState.THINKING, DisplayState.SPEAKING),
        (DisplayState.SPEAKING, DisplayState.IDLE),
        (DisplayState.SPEAKING, DisplayState.ERROR),
    ],
)
def test_pattern_transitions_are_continuous_even_when_interrupted(source, target):
    renderer = VoiceLensRenderer()
    before = renderer.render(source, 0, 1)
    start = renderer.render(target, 0, 1)
    assert start.tobytes() == before.tobytes()
    middle = renderer.render(target, 0, 1.3)
    interrupted = renderer.render(DisplayState.LISTENING, 0, 1.3)
    assert interrupted.tobytes() == middle.tobytes()
    soon_after = renderer.render(DisplayState.LISTENING, 0, 1.301)
    assert max(ImageStat.Stat(ImageChops.difference(interrupted, soon_after)).mean) < 1


def test_active_patterns_are_visibly_distinct_and_avoid_the_screen_edge():
    frames = [
        VoiceLensRenderer().render(state, 0, 0)
        for state in (DisplayState.IDLE, DisplayState.THINKING, DisplayState.SPEAKING)
    ]
    for left, right in ((0, 1), (0, 2), (1, 2)):
        difference = ImageChops.difference(frames[left], frames[right]).convert("L")
        assert sum(count for value, count in enumerate(difference.histogram()) if value >= 20) > 2500
    for frame in frames:
        for x in range(240):
            assert frame.getpixel((x, 0)) == (4, 8, 18)
            assert frame.getpixel((x, 239)) == (4, 8, 18)
        for y in range(240):
            assert frame.getpixel((0, y)) == (4, 8, 18)
            assert frame.getpixel((239, y)) == (4, 8, 18)


@pytest.mark.parametrize(
    ("state", "first_hash", "second_hash"),
    [
        (DisplayState.IDLE,
         "8afde625838be6406054d36691ab6a4ea42d073651f8482184388ad06c61452d",
         "904201528bf7a3e47d1db133a4f021e2e244e8078638e4ef17fe349a4e77246f"),
        (DisplayState.LISTENING,
         "f44690a51a97c60cf5e461a69420ffa71a60f71a927b855b17b6c36c110f8f19",
         "dfd0c1a60d351d41c3ebc5ad6effc42213db4fe462552ffb21941bc634950396"),
        (DisplayState.ERROR,
         "0bc71cb2dfbc76ed964c642c016ed4d83602cb777cb9058f4d36ee89ec205dda",
         "0bc71cb2dfbc76ed964c642c016ed4d83602cb777cb9058f4d36ee89ec205dda"),
        (DisplayState.UNAVAILABLE,
         "0bc71cb2dfbc76ed964c642c016ed4d83602cb777cb9058f4d36ee89ec205dda",
         "0bc71cb2dfbc76ed964c642c016ed4d83602cb777cb9058f4d36ee89ec205dda"),
    ],
)
def test_unchanged_states_match_original_frames(state, first_hash, second_hash):
    renderer = VoiceLensRenderer()
    renderer.render(state, 0, 0)
    first = renderer.render(state, 1, 2)
    second = renderer.render(state, 0, 4)
    assert hashlib.sha256(first.tobytes()).hexdigest() == first_hash
    assert hashlib.sha256(second.tobytes()).hexdigest() == second_hash


@pytest.mark.parametrize("target", [
    DisplayState.IDLE, DisplayState.LISTENING, DisplayState.ERROR, DisplayState.UNAVAILABLE,
])
@pytest.mark.parametrize("source", [DisplayState.THINKING, DisplayState.SPEAKING])
def test_original_states_are_restored_after_active_pattern_transition(source, target):
    renderer = VoiceLensRenderer()
    renderer.render(source, 0, 0)
    renderer.render(target, 0, 1)
    settled = renderer.render(target, 0, 1.6)
    original = VoiceLensRenderer().render(target, 0, 1.6)
    assert settled.tobytes() == original.tobytes()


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
