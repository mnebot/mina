import asyncio
import json
import logging
import queue
import time

import pytest

from mina.voice_capture import PostWakeCapture
from mina.voice_client import SatelliteVoiceClient, SatelliteVoiceError, _control


WAKE = b"\1\0" * 1280
SILENCE = b"\0\0" * 1280


class Source:
    def __init__(self):
        self.frames = queue.Queue()
        self.losses = 0

    def capture(self):
        return self.frames.get(timeout=2)

    def loss_count(self):
        return self.losses


class Wake:
    def is_detected(self, audio):
        return audio == WAKE


class Vad:
    def is_speech(self, audio):
        return any(audio)


class Player:
    def __init__(self):
        self.events = []
        self.on_first_audio = None

    async def start(self, identifier, rate, on_first_audio):
        self.on_first_audio = on_first_audio
        self.events.append(("start", identifier, rate))

    async def put(self, identifier, pcm):
        self.events.append(("audio", identifier, pcm))

    def finish(self, identifier):
        self.events.append(("finish", identifier))

    async def stop(self):
        self.events.append(("stop",))


class Connection:
    def __init__(self):
        self.sent = asyncio.Queue()
        self.incoming = asyncio.Queue()

    async def send(self, value):
        await self.sent.put(value)

    async def recv(self):
        return await self.incoming.get()

    def __aiter__(self):
        return self

    async def __anext__(self):
        value = await self.recv()
        if value is None:
            raise StopAsyncIteration
        return value


def response(kind, identifier, **fields):
    return json.dumps({"version": 1, "type": kind, "interaction_id": identifier, **fields})


def test_post_wake_streams_and_new_wake_discards_late_audio(caplog):
    input_pcm = b"PRIVATE_TRANSCRIPT_AND_SECRET_SENTINEL".ljust(len(WAKE), b"\0")
    response_pcm = b"PRIVATE_RESPONSE_SENTINEL".ljust(32, b"\0")

    async def run():
        source = Source()
        player = Player()
        connection = Connection()
        client = SatelliteVoiceClient(
            source, PostWakeCapture(Wake(), Vad(), silence_seconds=1, max_seconds=2), player
        )
        task = asyncio.create_task(client.run(connection))
        try:
            source.frames.put(SILENCE)
            await asyncio.sleep(0.02)
            assert connection.sent.empty()
            source.frames.put(WAKE)
            start = json.loads(await asyncio.wait_for(connection.sent.get(), 2))
            first = start["interaction_id"]
            assert start["type"] == "interaction.start"
            source.frames.put(input_pcm)
            chunk = json.loads(await asyncio.wait_for(connection.sent.get(), 2))
            assert chunk["type"] == "audio.chunk"
            assert await asyncio.wait_for(connection.sent.get(), 2) == input_pcm
            for _ in range(13):
                source.frames.put(SILENCE)
            while True:
                message = await asyncio.wait_for(connection.sent.get(), 2)
                if isinstance(message, str) and json.loads(message)["type"] == "input.end":
                    break
            await connection.incoming.put(response(
                "audio.output.start", first, sample_rate_hz=22050,
                channels=1, encoding="pcm_s16le",
            ))
            await connection.incoming.put(response(
                "audio.chunk", first, stream="output", sequence=0,
                byte_length=len(response_pcm),
            ))
            await connection.incoming.put(response_pcm)
            for _ in range(100):
                if ("audio", first, response_pcm) in player.events:
                    break
                await asyncio.sleep(0.01)
            assert ("audio", first, response_pcm) in player.events
            assert player.on_first_audio is not None
            player.on_first_audio(time.monotonic())
            assert f"Voice wake detected interaction_id={first}" in caplog.text
            assert f"Voice speech end interaction_id={first} wake_to_speech_end=" in caplog.text
            assert (
                f"Voice first audio interaction_id={first} "
                "end_of_speech_to_first_audio="
            ) in caplog.text
            assert "wake_to_first_audio=" in caplog.text
            assert "PRIVATE_TRANSCRIPT_AND_SECRET_SENTINEL" not in caplog.text
            assert "PRIVATE_RESPONSE_SENTINEL" not in caplog.text
            source.frames.put(WAKE)
            cancel = json.loads(await asyncio.wait_for(connection.sent.get(), 2))
            second_start = json.loads(await asyncio.wait_for(connection.sent.get(), 2))
            assert cancel["type"] == "interaction.cancel" and cancel["interaction_id"] == first
            second = second_start["interaction_id"]
            assert second_start["type"] == "interaction.start" and second != first
            await connection.incoming.put(response(
                "audio.chunk", first, stream="output", sequence=1, byte_length=2,
            ))
            await connection.incoming.put(b"\2\0")
            await asyncio.sleep(0.03)
            assert ("audio", first, b"\2\0") not in player.events
            assert player.events.count(("stop",)) >= 2
        finally:
            source.frames.put(SILENCE)
            await connection.incoming.put(None)
            await asyncio.wait_for(task, 2)

    caplog.set_level(logging.INFO, logger="mina.voice_client")
    asyncio.run(run())


def test_audio_loss_aborts_interaction_instead_of_sending_truncated_audio(caplog):
    async def run():
        source = Source()
        connection = Connection()
        client = SatelliteVoiceClient(
            source, PostWakeCapture(Wake(), Vad(), silence_seconds=1, max_seconds=2), Player()
        )
        task = asyncio.create_task(client.run(connection))
        try:
            source.frames.put(WAKE)
            start = json.loads(await asyncio.wait_for(connection.sent.get(), 2))
            source.losses = 1
            source.frames.put(WAKE)
            error = json.loads(await asyncio.wait_for(connection.sent.get(), 2))
            assert error["type"] == "interaction.error"
            assert error["interaction_id"] == start["interaction_id"]
            assert error["code"] == "audio_error"
            assert connection.sent.empty()
        finally:
            source.frames.put(SILENCE)
            await connection.incoming.put(None)
            await asyncio.wait_for(task, 2)

    asyncio.run(run())
    assert "Microphone audio was lost" in caplog.text


def test_audio_lost_while_detecting_wake_word_aborts_new_interaction():
    async def run():
        source = Source()
        connection = Connection()

        class SlowWake:
            def is_detected(self, audio):
                source.losses += 1
                return True

        client = SatelliteVoiceClient(
            source, PostWakeCapture(SlowWake(), Vad(), silence_seconds=1, max_seconds=2), Player()
        )
        task = asyncio.create_task(client.run(connection))
        try:
            source.frames.put(WAKE)
            start = json.loads(await asyncio.wait_for(connection.sent.get(), 2))
            source.frames.put(WAKE)
            error = json.loads(await asyncio.wait_for(connection.sent.get(), 2))
            assert error["type"] == "interaction.error"
            assert error["interaction_id"] == start["interaction_id"]
            assert error["code"] == "audio_error"
        finally:
            source.frames.put(SILENCE)
            await connection.incoming.put(None)
            await asyncio.wait_for(task, 2)

    asyncio.run(run())


def test_silence_after_wake_reports_an_audio_error():
    async def run():
        source = Source()
        connection = Connection()
        client = SatelliteVoiceClient(
            source, PostWakeCapture(Wake(), Vad(), silence_seconds=1, max_seconds=1), Player()
        )
        task = asyncio.create_task(client.run(connection))
        try:
            source.frames.put(WAKE)
            start = json.loads(await asyncio.wait_for(connection.sent.get(), 2))
            for _ in range(13):
                source.frames.put(SILENCE)
            error = json.loads(await asyncio.wait_for(connection.sent.get(), 2))
            assert error["type"] == "interaction.error"
            assert error["interaction_id"] == start["interaction_id"]
            assert error["code"] == "audio_error"
            assert connection.sent.empty()
        finally:
            source.frames.put(SILENCE)
            await connection.incoming.put(None)
            await asyncio.wait_for(task, 2)

    asyncio.run(run())


def test_out_of_sequence_output_is_rejected_without_playback():
    async def run():
        source = Source()
        player = Player()
        connection = Connection()
        client = SatelliteVoiceClient(
            source, PostWakeCapture(Wake(), Vad(), silence_seconds=1, max_seconds=2), player
        )
        task = asyncio.create_task(client.run(connection))
        source.frames.put(WAKE)
        start = json.loads(await asyncio.wait_for(connection.sent.get(), 2))
        identifier = start["interaction_id"]
        source.frames.put(WAKE)
        for _ in range(13):
            source.frames.put(SILENCE)
        while True:
            message = await asyncio.wait_for(connection.sent.get(), 2)
            if isinstance(message, str) and json.loads(message)["type"] == "input.end":
                break
        await connection.incoming.put(response(
            "audio.output.start", identifier, sample_rate_hz=16000,
            channels=1, encoding="pcm_s16le",
        ))
        await connection.incoming.put(response(
            "audio.chunk", identifier, stream="output", sequence=1, byte_length=2,
        ))
        await connection.incoming.put(b"\1\0")
        source.frames.put(SILENCE)
        with pytest.raises(SatelliteVoiceError, match="out of sequence"):
            await asyncio.wait_for(task, 2)
        assert not any(event[0] == "audio" for event in player.events)

    asyncio.run(run())


def test_wake_during_output_start_keeps_new_interaction_capturing():
    async def run():
        class SlowPlayer(Player):
            def __init__(self):
                super().__init__()
                self.starting = asyncio.Event()
                self.resume = asyncio.Event()
                self.stale_stopped = asyncio.Event()

            async def start(self, identifier, rate, on_first_audio):
                self.starting.set()
                await self.resume.wait()
                await super().start(identifier, rate, on_first_audio)

            async def stop(self):
                await super().stop()
                if any(event[0] == "start" for event in self.events):
                    self.stale_stopped.set()

        source = Source()
        player = SlowPlayer()
        connection = Connection()
        client = SatelliteVoiceClient(
            source, PostWakeCapture(Wake(), Vad(), silence_seconds=1, max_seconds=2), player
        )
        task = asyncio.create_task(client.run(connection))
        try:
            source.frames.put(WAKE)
            first = json.loads(await asyncio.wait_for(connection.sent.get(), 2))["interaction_id"]
            source.frames.put(WAKE)
            for _ in range(13):
                source.frames.put(SILENCE)
            while True:
                message = await asyncio.wait_for(connection.sent.get(), 2)
                if isinstance(message, str) and json.loads(message)["type"] == "input.end":
                    break
            await connection.incoming.put(response(
                "audio.output.start", first, sample_rate_hz=16000,
                channels=1, encoding="pcm_s16le",
            ))
            await asyncio.wait_for(player.starting.wait(), 2)
            source.frames.put(WAKE)
            cancel = json.loads(await asyncio.wait_for(connection.sent.get(), 2))
            second = json.loads(await asyncio.wait_for(connection.sent.get(), 2))
            assert cancel["type"] == "interaction.cancel" and cancel["interaction_id"] == first
            assert second["type"] == "interaction.start"
            player.resume.set()
            await asyncio.wait_for(player.stale_stopped.wait(), 2)
            source.frames.put(WAKE)
            chunk = json.loads(await asyncio.wait_for(connection.sent.get(), 2))
            assert chunk["type"] == "audio.chunk"
            assert chunk["interaction_id"] == second["interaction_id"]
            assert await asyncio.wait_for(connection.sent.get(), 2) == WAKE
        finally:
            player.resume.set()
            source.frames.put(SILENCE)
            await connection.incoming.put(None)
            await asyncio.wait_for(task, 2)

    asyncio.run(run())


def test_stale_error_cannot_finish_a_new_interaction(caplog):
    async def run():
        class SlowStopPlayer(Player):
            def __init__(self):
                super().__init__()
                self.block_next_stop = False
                self.stopping = asyncio.Event()
                self.resume = asyncio.Event()

            async def stop(self):
                if self.block_next_stop:
                    self.block_next_stop = False
                    self.stopping.set()
                    await self.resume.wait()
                await super().stop()

        source = Source()
        player = SlowStopPlayer()
        connection = Connection()
        client = SatelliteVoiceClient(
            source, PostWakeCapture(Wake(), Vad(), silence_seconds=1, max_seconds=2), player
        )
        task = asyncio.create_task(client.run(connection))
        try:
            source.frames.put(WAKE)
            first = json.loads(await asyncio.wait_for(connection.sent.get(), 2))["interaction_id"]
            player.block_next_stop = True
            await connection.incoming.put(response("interaction.error", first, code="model_error"))
            await asyncio.wait_for(player.stopping.wait(), 2)
            source.frames.put(WAKE)
            # Finish the current capture before another wake can be detected.
            for _ in range(13):
                source.frames.put(SILENCE)
            while True:
                message = await asyncio.wait_for(connection.sent.get(), 2)
                if isinstance(message, str) and json.loads(message)["type"] == "input.end":
                    break
            source.frames.put(WAKE)
            cancel = json.loads(await asyncio.wait_for(connection.sent.get(), 2))
            second = json.loads(await asyncio.wait_for(connection.sent.get(), 2))
            assert cancel["interaction_id"] == first
            assert second["type"] == "interaction.start"
            player.resume.set()
            await asyncio.sleep(0)
            source.frames.put(WAKE)
            chunk = json.loads(await asyncio.wait_for(connection.sent.get(), 2))
            assert chunk["type"] == "audio.chunk"
            assert chunk["interaction_id"] == second["interaction_id"]
            assert await asyncio.wait_for(connection.sent.get(), 2) == WAKE
            assert "Central voice interaction failed: model_error" not in caplog.text
        finally:
            player.resume.set()
            source.frames.put(SILENCE)
            await connection.incoming.put(None)
            await asyncio.wait_for(task, 2)

    asyncio.run(run())


@pytest.mark.parametrize("value", [
    '{"version":1,"version":1,"type":"response.end","interaction_id":"550e8400-e29b-41d4-a716-446655440000"}',
    response("audio.output.start", "550e8400-e29b-41d4-a716-446655440000",
             sample_rate_hz=True, channels=1, encoding="pcm_s16le"),
    response("audio.chunk", "550e8400-e29b-41d4-a716-446655440000",
             stream="output", sequence=0, byte_length=3),
    response("response.end", "550e8400-e29b-11d4-a716-446655440000"),
])
def test_invalid_central_messages_fail_without_echoing_input(value):
    with pytest.raises(SatelliteVoiceError) as error:
        _control(value)
    assert value not in str(error.value)
