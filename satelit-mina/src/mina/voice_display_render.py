"""Render the local voice state as an animated, circular lens."""

from dataclasses import dataclass, fields
import math

from PIL import Image, ImageDraw, ImageFilter

from .voice_display_state import DisplayState


@dataclass(frozen=True)
class _Lens:
    iris: float
    core: float
    opacity: float
    x: float = 0.0
    y: float = 0.0
    amber: float = 0.0
    thinking: float = 0.0
    speaking: float = 0.0


def _interpolate(start: _Lens, end: _Lens, amount: float) -> _Lens:
    return _Lens(
        *(getattr(start, item.name) * (1 - amount) + getattr(end, item.name) * amount
          for item in fields(_Lens))
    )


def _target(state: DisplayState, now: float, level: float) -> _Lens:
    if state == DisplayState.IDLE:
        breath = (1 + math.sin(2 * math.pi * now / 7)) / 2
        return _Lens(1.0, 0.92 + 0.13 * breath, 0.45 + 0.20 * breath)
    if state == DisplayState.LISTENING:
        return _Lens(1.10, 1.0 + 0.22 * level, 0.85)
    if state == DisplayState.THINKING:
        phase = 2 * math.pi * now / 4
        return _Lens(1.0, 0.96 + 0.04 * math.sin(phase), 0.46 + 0.06 * math.sin(phase),
                     0.06 * math.cos(phase), 0.035 * math.sin(phase), thinking=1.0)
    if state == DisplayState.SPEAKING:
        return _Lens(0.70 + 0.12 * level, 0.90 + 0.55 * level, 0.70 + 0.20 * level,
                     speaking=1.0)
    if state in (DisplayState.ERROR, DisplayState.UNAVAILABLE):
        pulse = (1 + math.sin(2 * math.pi * now / 4)) / 2
        return _Lens(0.94, 0.92 + 0.06 * pulse, 0.45 + 0.12 * pulse, amber=1.0)
    raise ValueError("Invalid display state")


def _color(blue: tuple[int, int, int], amber: tuple[int, int, int], mix: float) -> tuple[int, int, int]:
    return (
        round(blue[0] * (1 - mix) + amber[0] * mix),
        round(blue[1] * (1 - mix) + amber[1] * mix),
        round(blue[2] * (1 - mix) + amber[2] * mix),
    )


def _radial_gradient() -> Image.Image:
    size = 256
    image = Image.new("L", (size, size))
    values = []
    for y in range(size):
        for x in range(size):
            distance = math.hypot((x + 0.5 - size / 2) / (size / 2),
                                  (y + 0.5 - size / 2) / (size / 2))
            falloff = max(0.0, 1.0 - distance)
            values.append(round(255 * falloff * falloff * (3 - 2 * falloff)))
    image.putdata(values)
    return image


class VoiceLensRenderer:
    """Render frames from a state and a normalized audio level, without hardware access."""

    def __init__(self, size: int = 240) -> None:
        if size < 32:
            raise ValueError("Display size must be at least 32 pixels")
        self.size = size
        self._gradient = _radial_gradient()
        self._state: DisplayState | None = None
        self._previous: _Lens | None = None
        self._transition_started = 0.0
        self._last_time: float | None = None
        self._level = 0.0
        self._voice = 0.0

    def render(self, state: DisplayState, level: float, now: float) -> Image.Image:
        if not math.isfinite(level) or not math.isfinite(now):
            raise ValueError("Display level and time must be finite")
        if self._last_time is not None:
            if now < self._last_time:
                raise ValueError("Display time must not move backwards")
            elapsed = now - self._last_time
            clamped = max(0.0, min(1.0, level))
            self._level += (1 - math.exp(-elapsed / 0.33)) * (clamped - self._level)
            # Speech RMS is rarely above 0.25, so boost it and follow it faster than other states.
            voice = math.sqrt(min(1.0, 4 * clamped))
            tau = 0.08 if voice > self._voice else 0.22
            self._voice += (1 - math.exp(-elapsed / tau)) * (voice - self._voice)
        self._last_time = now

        if self._state is None:
            self._state = state
            self._previous = _target(state, now, self._level)
            self._transition_started = now - 0.6
        assert self._previous is not None
        current = self._current(now)
        if state != self._state:
            self._previous = current
            self._transition_started = now
            self._state = state
            current = self._current(now)
        return self._draw(current, now)

    def _current(self, now: float) -> _Lens:
        assert self._previous is not None and self._state is not None
        progress = min(1.0, (now - self._transition_started) / 0.6)
        eased = progress * progress * (3 - 2 * progress)
        level = self._voice if self._state == DisplayState.SPEAKING else self._level
        return _interpolate(self._previous, _target(self._state, now, level), eased)

    def _draw(self, lens: _Lens, now: float) -> Image.Image:
        size = self.size
        image = Image.new("RGB", (size, size), (4, 8, 18))
        draw = ImageDraw.Draw(image)
        inset = max(2, round(size * 0.025))
        draw.ellipse((inset, inset, size - inset - 1, size - inset - 1), outline=(19, 30, 45))
        glass = round(size * 0.16)
        draw.arc((glass, glass, size - glass, size - glass), 205, 265, fill=(13, 25, 41), width=1)
        self._glow(image, size * 0.85 * lens.iris, 0, 0,
                   _color((22, 62, 115), (90, 48, 16), lens.amber), 0.70)
        self._glow(image, size * 0.48 * lens.core, lens.x, lens.y,
                   _color((59, 130, 246), (229, 145, 52), lens.amber), lens.opacity)
        self._glow(image, size * 0.13 * lens.core, lens.x, lens.y,
                   _color((147, 197, 253), (255, 202, 110), lens.amber), lens.opacity * 0.42)
        if lens.speaking > 0:
            mask = Image.new("L", (size, size))
            rings = ImageDraw.Draw(mask)
            center = size / 2
            for index in range(3):
                travel = (now / 1.2 + index / 3) % 1
                radius = size * (0.07 + travel * (0.21 + 0.07 * self._voice))
                fade = min(1.0, travel / 0.15, (1 - travel) / 0.35)
                rings.ellipse((center - radius, center - radius, center + radius, center + radius),
                              outline=round((190 + 65 * self._voice) * fade * lens.speaking),
                              width=max(1, round(size * (0.02 + 0.018 * self._voice))))
            mask = mask.filter(ImageFilter.GaussianBlur(size * 0.005))
            image.paste((147, 197, 253), (0, 0, size, size), mask)
        if lens.thinking > 0:
            for index in range(3):
                angle = math.tau * (now / 4 + index / 3)
                self._glow(image, size * 0.18, 0.36 * math.cos(angle), 0.27 * math.sin(angle),
                           (147, 197, 253), 0.90 * lens.thinking)
        return image

    def _glow(
        self, image: Image.Image, diameter: float, x: float, y: float,
        color: tuple[int, int, int], opacity: float,
    ) -> None:
        width = max(1, round(diameter))
        mask = self._gradient.resize((width, width), Image.Resampling.BILINEAR)
        mask = mask.point(lambda value: round(value * opacity))
        left = round((self.size - width) / 2 + x * self.size / 2)
        top = round((self.size - width) / 2 + y * self.size / 2)
        image.paste(color, (left, top, left + width, top + width), mask)
