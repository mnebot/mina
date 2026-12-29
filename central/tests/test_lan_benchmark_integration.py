import asyncio
from contextlib import asynccontextmanager
import json
from pathlib import Path
import queue
import sys
import time

import pytest
from websockets.asyncio.server import serve

from mina_central import listener, tailscale


_satellite_src = str(Path(__file__).resolve().parents[2] / "satelit-mina" / "src")
sys.path.insert(0, _satellite_src)
try:
    from mina import lan_benchmark_transport, secure_transport
    from mina.audio import WAKE_WORD_FRAME_SAMPLES
    from mina.voice_capture import PostWakeCapture
    from mina.voice_client import SatelliteVoiceClient, SatelliteVoiceError
except ImportError:
    sys.path.remove(_satellite_src)
    raise
else:
    sys.path.remove(_satellite_src)


WAKE = b"\1\0" * WAKE_WORD_FRAME_SAMPLES
SILENCE = b"\0\0" * WAKE_WORD_FRAME_SAMPLES
RESPONSE = b"\2\0"


class Source:
    def __init__(self):
        self.frames = queue.Queue()

    def capture(self):
        try:
            return self.frames.get(timeout=0.2)
        except queue.Empty:
            return SILENCE

    def loss_count(self):
        return 0


class Wake:
    def is_detected(self, audio):
        return audio == WAKE


class Vad:
    def is_speech(self, audio):
        return any(audio)


class Player:
    def __init__(self):
        self.events = asyncio.Queue()
        self.callback = None
        self.stop_count = 0
        self.third_stop = asyncio.Event()

    async def start(self, identifier, rate, on_first_audio):
        self.callback = on_first_audio
        await self.events.put(("start", identifier, rate))

    async def put(self, identifier, pcm):
        await self.events.put(("audio", identifier, pcm))
        if self.callback is not None:
            callback, self.callback = self.callback, None
            callback(time.monotonic())

    def finish(self, identifier):
        self.events.put_nowait(("finish", identifier))

    async def stop(self):
        self.stop_count += 1
        if self.stop_count >= 3:
            self.third_stop.set()

    async def next(self, kind):
        while True:
            event = await asyncio.wait_for(self.events.get(), 2)
            if event[0] == kind:
                return event


def _control(kind, identifier, **fields):
    return json.dumps({
        "version": 1, "type": kind, "interaction_id": identifier, **fields,
    })


def test_direct_lan_voice_exchange_orders_audio_and_handles_error(monkeypatch, caplog):
    async def run():
        ready = asyncio.get_running_loop().create_future()
        received = []
        request_ids = []

        async def handle(connection):
            for index in range(2):
                while True:
                    message = await connection.recv()
                    assert isinstance(message, str)
                    control = json.loads(message)
                    received.append(control["type"])
                    if control["type"] == "interaction.cancel":
                        continue
                    assert control["type"] == "interaction.start"
                    identifier = control["interaction_id"]
                    request_ids.append(identifier)
                    break

                while True:
                    message = await connection.recv()
                    assert isinstance(message, str)
                    control = json.loads(message)
                    received.append(control["type"])
                    if control["type"] == "audio.chunk":
                        pcm = await connection.recv()
                        assert isinstance(pcm, bytes)
                        assert len(pcm) == control["byte_length"]
                    elif control["type"] == "input.end":
                        break
                    else:
                        raise AssertionError(f"Unexpected client message: {control['type']}")

                if index == 0:
                    await connection.send(_control(
                        "audio.output.start", identifier,
                        sample_rate_hz=22050, channels=1, encoding="pcm_s16le",
                    ))
                    await connection.send(_control(
                        "audio.chunk", identifier, stream="output", sequence=0,
                        byte_length=len(RESPONSE),
                    ))
                    await connection.send(RESPONSE)
                    await connection.send(_control("response.end", identifier))
                else:
                    await connection.send(_control(
                        "interaction.error", identifier, code="model_error",
                    ))

        def local_server(handler, _address, _port, **kwargs):
            context = serve(handler, "127.0.0.1", 0, **kwargs)

            @asynccontextmanager
            async def started():
                async with context as server:
                    ready.set_result(server.sockets[0].getsockname()[1])
                    yield server

            return started()

        # Loopback keeps this integration test local; private-LAN address policy is tested separately.
        def loopback_address(_address):
            return "127.0.0.1"

        monkeypatch.setattr(listener, "validate_lan_benchmark_address", loopback_address)
        monkeypatch.setattr(lan_benchmark_transport, "validate_lan_benchmark_address", loopback_address)
        monkeypatch.setattr(listener, "serve", local_server)
        monkeypatch.setattr(
            tailscale, "local_address", lambda *_: pytest.fail("Unexpected Tailscale lookup")
        )
        monkeypatch.setattr(
            secure_transport, "resolve_route", lambda *_: pytest.fail("Unexpected secure route lookup")
        )
        server = asyncio.create_task(
            listener.serve_lan_benchmark("192.168.50.1", 8765, handle)
        )
        worker = None
        try:
            port = await asyncio.wait_for(ready, 2)
            source = Source()
            player = Player()
            client = SatelliteVoiceClient(
                source, PostWakeCapture(Wake(), Vad(), silence_seconds=1, max_seconds=2), player
            )
            transport = lan_benchmark_transport.LanBenchmarkVoiceTransport(
                "192.168.50.1", port
            )

            async def connected(websocket):
                try:
                    await client.run(websocket)
                except SatelliteVoiceError:
                    raise lan_benchmark_transport.LanBenchmarkTransportError(
                        "LAN benchmark voice connection failed"
                    ) from None

            worker = asyncio.create_task(transport.run(connected))
            for frame in [WAKE, WAKE, *([SILENCE] * 13)]:
                source.frames.put(frame)
            first_audio = await player.next("audio")
            first_id = first_audio[1]
            assert first_audio[2] == RESPONSE
            assert await player.next("finish") == ("finish", first_id)

            for frame in [WAKE, WAKE, *([SILENCE] * 13)]:
                source.frames.put(frame)
            await asyncio.wait_for(player.third_stop.wait(), 2)

            assert len(request_ids) == 2 and request_ids[0] != request_ids[1]
            first_end = received.index("input.end")
            first_messages = received[: first_end + 1]
            second_messages = received[first_end + 1 :]
            assert first_messages[0] == "interaction.start"
            assert first_messages[-1] == "input.end"
            assert all(kind == "audio.chunk" for kind in first_messages[1:-1])
            assert second_messages[:2] == ["interaction.cancel", "interaction.start"]
            assert second_messages[-1] == "input.end"
            assert all(kind == "audio.chunk" for kind in second_messages[2:-1])
            assert "Central voice interaction failed: model_error" in caplog.text
            assert f"Voice first audio interaction_id={first_id} " in caplog.text
        finally:
            if worker is not None:
                worker.cancel()
                await asyncio.gather(worker, return_exceptions=True)
            server.cancel()
            await asyncio.gather(server, return_exceptions=True)

    caplog.set_level("INFO", logger="mina.voice_client")
    asyncio.run(run())
