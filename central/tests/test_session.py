import asyncio
import json

import pytest

from mina_central import session as session_module
from mina_central.session import (
    InteractionCancelled,
    MAX_INPUT_BYTES,
    SessionClosed,
    SessionFault,
    VoiceSession,
)


FIRST = "550e8400-e29b-41d4-a716-446655440000"
SECOND = "550e8400-e29b-41d4-a716-446655440001"
THIRD = "550e8400-e29b-41d4-a716-446655440002"


def control(kind: str, identifier: str = FIRST, **fields: object) -> str:
    return json.dumps({"version": 1, "type": kind, "interaction_id": identifier, **fields})


def start_input(session: VoiceSession, identifier: str = FIRST) -> None:
    session.receive_text(control("interaction.start", identifier))


def send_input(session: VoiceSession, sequence: int, pcm: bytes, identifier: str = FIRST) -> None:
    session.receive_text(control(
        "audio.chunk",
        identifier,
        stream="input",
        sequence=sequence,
        byte_length=len(pcm),
    ))
    session.receive_binary(pcm)


def finish_input(session: VoiceSession, identifier: str = FIRST) -> None:
    session.receive_text(control("input.end", identifier))


def test_fragmented_input_and_ordered_output() -> None:
    async def run() -> None:
        session = VoiceSession()
        start_input(session)
        send_input(session, 0, b"\x01\x02")
        send_input(session, 1, b"\x03\x04")
        finish_input(session)
        utterance = await session.next_utterance()
        assert utterance.pcm == b"\x01\x02\x03\x04"
        await session.start_output(FIRST, 22050)
        await session.send_audio(FIRST, b"\x05\x06")
        await session.finish_output(FIRST)
        frames = [await session.next_output() for _ in range(3)]
        assert [frame.control["type"] for frame in frames] == [
            "audio.output.start", "audio.chunk", "response.end"
        ]
        assert frames[1].control["sequence"] == 0
        assert frames[1].pcm == b"\x05\x06"
        session.receive_text(control("interaction.cancel"))
        start_input(session, SECOND)
        session.close()

    asyncio.run(run())


def test_input_exactly_at_limit_is_accepted_and_next_sample_is_rejected() -> None:
    session = VoiceSession()
    start_input(session)
    for sequence in range(MAX_INPUT_BYTES // 32000):
        send_input(session, sequence, b"\0" * 32000)
    finish_input(session)
    assert len(asyncio.run(session.next_utterance()).pcm) == MAX_INPUT_BYTES
    session.close()

    session = VoiceSession()
    start_input(session)
    for sequence in range(MAX_INPUT_BYTES // 32000):
        send_input(session, sequence, b"\0" * 32000)
    with pytest.raises(SessionFault) as error:
        session.receive_text(control(
            "audio.chunk", stream="input", sequence=25, byte_length=2
        ))
    assert error.value.code == "audio_error"
    with pytest.raises(SessionClosed):
        finish_input(session)


@pytest.mark.parametrize("failure", ["sequence", "direction", "interleaved", "length"])
def test_invalid_input_closes_the_session(failure: str) -> None:
    session = VoiceSession()
    start_input(session)
    if failure in ("interleaved", "length"):
        session.receive_text(control("audio.chunk", stream="input", sequence=0, byte_length=2))
    with pytest.raises(SessionFault, match="invalid_message"):
        if failure == "sequence":
            session.receive_text(control("audio.chunk", stream="input", sequence=1, byte_length=2))
        elif failure == "direction":
            session.receive_text(control("audio.chunk", stream="output", sequence=0, byte_length=2))
        elif failure == "interleaved":
            session.receive_text(control("input.end"))
        else:
            session.receive_binary(b"\0" * 4)
    with pytest.raises(SessionClosed):
        start_input(session, SECOND)


def test_identifiers_cannot_be_reused_after_multiple_cancellations() -> None:
    session = VoiceSession()
    start_input(session)
    session.receive_text(control("interaction.cancel"))
    start_input(session, SECOND)
    session.receive_text(control("interaction.cancel", SECOND))
    with pytest.raises(SessionFault, match="invalid_message"):
        start_input(session)


def test_seen_identifier_storage_is_bounded(monkeypatch) -> None:
    monkeypatch.setattr(session_module, "MAX_INTERACTIONS_PER_SESSION", 2)
    session = VoiceSession()
    start_input(session)
    session.receive_text(control("interaction.cancel"))
    start_input(session, SECOND)
    session.receive_text(control("interaction.cancel", SECOND))
    with pytest.raises(SessionFault, match="overloaded"):
        start_input(session, THIRD)


def test_output_backpressure_and_cancellation_discard_stale_frames() -> None:
    async def run() -> None:
        session = VoiceSession()
        start_input(session)
        send_input(session, 0, b"\0\0")
        finish_input(session)
        utterance = await session.next_utterance()
        await session.start_output(FIRST, 22050)
        for _ in range(3):
            await session.send_audio(FIRST, b"\0\0")
        blocked = asyncio.create_task(session.send_audio(FIRST, b"\1\1"))
        await asyncio.sleep(0)
        await asyncio.sleep(0)
        assert not blocked.done()
        session.receive_text(control("interaction.cancel"))
        assert utterance.cancelled.is_set()
        with pytest.raises(InteractionCancelled):
            await blocked
        start_input(session, SECOND)
        send_input(session, 0, b"\0\0", SECOND)
        finish_input(session, SECOND)
        await session.next_utterance()
        new_output = asyncio.create_task(session.start_output(SECOND, 22050))
        frame = await asyncio.wait_for(session.next_output(), 1)
        await new_output
        assert frame.control["interaction_id"] == SECOND
        session.close()

    asyncio.run(run())


def test_output_backpressure_resumes_in_order() -> None:
    async def run() -> None:
        session = VoiceSession()
        start_input(session)
        send_input(session, 0, b"\0\0")
        finish_input(session)
        await session.next_utterance()
        await session.start_output(FIRST, 22050)
        for value in range(3):
            await session.send_audio(FIRST, bytes([value, value]))
        blocked = asyncio.create_task(session.send_audio(FIRST, b"\3\3"))
        await asyncio.sleep(0)
        await asyncio.sleep(0)
        assert not blocked.done()
        assert (await session.next_output()).control["type"] == "audio.output.start"
        await asyncio.wait_for(blocked, 1)
        frames = [await session.next_output() for _ in range(4)]
        assert [frame.control["sequence"] for frame in frames] == [0, 1, 2, 3]
        assert [frame.pcm for frame in frames] == [
            b"\0\0", b"\1\1", b"\2\2", b"\3\3"
        ]
        session.close()

    asyncio.run(run())


def test_output_already_dequeued_is_obsolete_after_cancellation() -> None:
    async def run() -> None:
        session = VoiceSession()
        start_input(session)
        send_input(session, 0, b"\0\0")
        finish_input(session)
        await session.next_utterance()
        await session.start_output(FIRST, 22050)
        frame = await session.next_output()
        assert session.can_send(frame)
        session.receive_text(control("interaction.cancel"))
        start_input(session, SECOND)
        assert not session.can_send(frame)
        session.close()

    asyncio.run(run())


def test_disconnect_wakes_waiters_and_cancels_active_interaction() -> None:
    async def run() -> None:
        session = VoiceSession()
        start_input(session)
        send_input(session, 0, b"\0\0")
        finish_input(session)
        utterance = await session.next_utterance()
        waiting_input = asyncio.create_task(session.next_utterance())
        waiting_output = asyncio.create_task(session.next_output())
        await asyncio.sleep(0)
        session.close()
        assert utterance.cancelled.is_set()
        for task in (waiting_input, waiting_output):
            with pytest.raises(SessionClosed):
                await task
        with pytest.raises(SessionClosed):
            session.receive_text(control("interaction.start", SECOND))

    asyncio.run(run())


def test_processing_error_is_ordered_and_finishes_only_its_interaction() -> None:
    async def run() -> None:
        session = VoiceSession()
        start_input(session)
        send_input(session, 0, b"\0\0")
        finish_input(session)
        await session.next_utterance()
        await session.start_output(FIRST, 22050)
        await session.fail_interaction(FIRST, "tts_error")
        assert (await session.next_output()).control["type"] == "audio.output.start"
        error = await session.next_output()
        assert error.control == {
            "version": 1, "type": "interaction.error", "interaction_id": FIRST, "code": "tts_error",
        }
        assert session.can_send(error)
        start_input(session, SECOND)
        session.close()

    asyncio.run(run())
