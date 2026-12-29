import pytest

from mina.voice_display_level import pcm_level


def test_pcm_level_is_bounded_and_silence_is_zero():
    assert pcm_level(b"") == 0.0
    assert pcm_level(b"\0\0" * 8) == 0.0
    assert pcm_level(b"\0\x40" * 8) == pytest.approx(0.5)
    assert pcm_level(b"\0\x80" * 8) == 1.0
    with pytest.raises(ValueError):
        pcm_level(b"\0")
