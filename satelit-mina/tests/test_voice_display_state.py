from mina.voice_display_state import DisplayState, VoiceDisplayState


def test_state_follows_current_interaction_and_ignores_stale_events():
    display = VoiceDisplayState()
    assert display.state == DisplayState.UNAVAILABLE

    display.connected()
    assert display.state == DisplayState.IDLE
    display.listening("first")
    assert display.state == DisplayState.LISTENING
    display.thinking("first")
    assert display.state == DisplayState.THINKING
    display.speaking("first")
    assert display.state == DisplayState.SPEAKING

    display.listening("second")
    display.finished("first")
    display.failed("first")
    assert display.state == DisplayState.LISTENING
    display.thinking("second")
    display.speaking("second")
    display.finished("second")
    assert display.state == DisplayState.IDLE


def test_disconnection_takes_priority_until_reconnected():
    display = VoiceDisplayState()
    display.connected()
    display.listening("first")
    display.disconnected()
    display.thinking("first")
    display.speaking("first")
    display.listening("second")
    assert display.state == DisplayState.UNAVAILABLE

    display.connected()
    assert display.state == DisplayState.IDLE
    display.finished("first")
    assert display.state == DisplayState.IDLE


def test_interaction_error_expires_or_is_replaced_by_new_wake():
    now = [10.0]
    display = VoiceDisplayState(clock=lambda: now[0], error_seconds=2.0)
    display.connected()
    display.listening("first")
    display.failed("first")
    assert display.state == DisplayState.ERROR

    now[0] = 11.9
    assert display.state == DisplayState.ERROR
    now[0] = 12.0
    assert display.state == DisplayState.IDLE

    display.listening("second")
    display.failed("second")
    display.listening("third")
    assert display.state == DisplayState.LISTENING
    now[0] = 20.0
    assert display.state == DisplayState.LISTENING
