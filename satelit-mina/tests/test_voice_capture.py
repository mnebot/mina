import pytest

from mina.audio import SAMPLE_RATE, SAMPLE_WIDTH, VAD_FRAME_SAMPLES, WAKE_WORD_FRAME_SAMPLES
from mina.voice_capture import PostWakeCapture, VoiceCaptureError


FRAME = b"\1\0" * WAKE_WORD_FRAME_SAMPLES
SILENCE = b"\0\0" * WAKE_WORD_FRAME_SAMPLES


class Wake:
    def is_detected(self, audio):
        return audio == FRAME


class Vad:
    def is_speech(self, audio):
        assert len(audio) == VAD_FRAME_SAMPLES * SAMPLE_WIDTH
        return audio != b"\0" * len(audio)


def test_audio_is_streamed_only_after_wake_and_ends_on_silence():
    capture = PostWakeCapture(Wake(), Vad(), silence_seconds=1, max_seconds=2)
    assert capture.process(SILENCE) == []
    assert [event.kind for event in capture.process(FRAME)] == ["start"]
    assert capture.process(SILENCE) == []
    speech = capture.process(FRAME)
    assert [event.kind for event in speech] == ["audio"]
    assert speech[0].pcm == FRAME
    events = []
    while not any(event.kind == "end" for event in events):
        events = capture.process(SILENCE)
    assert [event.kind for event in events][-1] == "end"
    assert capture.process(SILENCE) == []


@pytest.mark.parametrize(("silence_seconds", "silent_frames"), [(None, 13), (2, 25)])
def test_default_silence_is_one_second_and_override_is_preserved(
    silence_seconds, silent_frames
):
    options = {} if silence_seconds is None else {"silence_seconds": silence_seconds}
    capture = PostWakeCapture(Wake(), Vad(), **options)
    capture.process(FRAME)
    assert [event.kind for event in capture.process(FRAME)] == ["audio"]

    for _ in range(silent_frames - 1):
        assert all(event.kind != "end" for event in capture.process(SILENCE))
    events = capture.process(SILENCE)
    assert events[-1].kind == "end"


def test_capture_stops_at_exact_twenty_five_second_limit():
    capture = PostWakeCapture(Wake(), Vad())
    capture.process(FRAME)
    samples = 0
    events = []
    while not any(event.kind == "end" for event in events):
        events = capture.process(FRAME)
        samples += sum(len(event.pcm) // SAMPLE_WIDTH for event in events)
    assert samples == SAMPLE_RATE * 25


def test_no_speech_reports_empty_and_invalid_frames_fail():
    capture = PostWakeCapture(Wake(), Vad(), silence_seconds=1, max_seconds=1)
    capture.process(FRAME)
    events = []
    while not events:
        events = capture.process(SILENCE)
    assert [event.kind for event in events] == ["empty"]
    with pytest.raises(VoiceCaptureError):
        capture.process(b"\0")


def test_reset_prevents_captured_speech_after_connection_loss():
    capture = PostWakeCapture(Wake(), Vad(), silence_seconds=1, max_seconds=2)
    capture.process(FRAME)
    capture.reset()
    assert capture.process(SILENCE) == []
