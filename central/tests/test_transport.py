import asyncio
import json

from websockets.asyncio.client import connect
from websockets.asyncio.server import serve
from websockets.exceptions import ConnectionClosed

from mina_central.session import VoiceSession
from mina_central.transport import run_session


ID = "550e8400-e29b-41d4-a716-446655440000"


def control(kind: str, **fields: object) -> str:
    return json.dumps({"version": 1, "type": kind, "interaction_id": ID, **fields})


def test_fragmented_voice_over_simulated_local_websocket() -> None:
    async def run() -> None:
        received = []

        async def handler(connection):
            session = VoiceSession()

            async def process():
                utterance = await session.next_utterance()
                received.append(utterance.pcm)
                await session.start_output(ID, 22050)
                await session.send_audio(ID, b"\x05\x06")
                await session.finish_output(ID)

            worker = asyncio.create_task(process())
            try:
                await run_session(connection, session)
            finally:
                await worker

        async with serve(handler, "127.0.0.1", 0) as server:
            port = server.sockets[0].getsockname()[1]
            async with connect(f"ws://127.0.0.1:{port}", proxy=None) as client:
                await client.send(control("interaction.start"))
                for sequence, pcm in enumerate((b"\x01\x02", b"\x03\x04")):
                    await client.send(control(
                        "audio.chunk", stream="input", sequence=sequence, byte_length=len(pcm)
                    ))
                    await client.send(pcm)
                await client.send(control("input.end"))
                assert json.loads(await client.recv())["type"] == "audio.output.start"
                chunk = json.loads(await client.recv())
                assert chunk["type"] == "audio.chunk"
                assert chunk["sequence"] == 0
                assert await client.recv() == b"\x05\x06"
                assert json.loads(await client.recv())["type"] == "response.end"
        assert received == [b"\x01\x02\x03\x04"]

    asyncio.run(run())


def test_protocol_error_is_sent_before_connection_closes() -> None:
    async def run() -> None:
        async def handler(connection):
            await run_session(connection, VoiceSession())

        async with serve(handler, "127.0.0.1", 0) as server:
            port = server.sockets[0].getsockname()[1]
            async with connect(f"ws://127.0.0.1:{port}", proxy=None) as client:
                await client.send(control("interaction.start"))
                await client.send(control("audio.chunk", stream="input", sequence=1, byte_length=2))
                result = json.loads(await client.recv())
                assert result == {
                    "version": 1,
                    "type": "interaction.error",
                    "interaction_id": ID,
                    "code": "invalid_message",
                }
                try:
                    await client.recv()
                except ConnectionClosed as error:
                    assert error.rcvd.code == 1008
                else:
                    raise AssertionError("Expected the connection to close")

    asyncio.run(run())


def test_error_delivery_finishes_before_the_writer_closes() -> None:
    async def run() -> None:
        sending = asyncio.Event()
        release = asyncio.Event()
        closed = asyncio.Event()

        class FakeConnection:
            def __init__(self):
                self.messages = iter([
                    control("interaction.start"),
                    control("audio.chunk", stream="input", sequence=1, byte_length=2),
                ])

            def __aiter__(self):
                return self

            async def __anext__(self):
                try:
                    return next(self.messages)
                except StopIteration:
                    raise StopAsyncIteration

            async def send(self, message):
                sending.set()
                await release.wait()

            async def close(self, **kwargs):
                closed.set()

        task = asyncio.create_task(run_session(FakeConnection(), VoiceSession()))
        await asyncio.wait_for(sending.wait(), 1)
        await asyncio.sleep(0)
        assert not closed.is_set()
        release.set()
        await asyncio.wait_for(task, 1)
        assert closed.is_set()

    asyncio.run(run())
