import asyncio
from contextlib import asynccontextmanager
import logging
from pathlib import Path
import queue
import socket
import sys
import threading

import pytest
from websockets.asyncio.client import connect
from websockets.asyncio.server import serve
from websockets.exceptions import InvalidStatus

from mina_central import history, listener, ollama, pipeline, tailscale, tts
from mina_central.voice_connection import handle_voice_connection


_satellite_src = str(Path(__file__).resolve().parents[2] / "satelit-mina" / "src")
sys.path.insert(0, _satellite_src)
try:
    from mina import secure_transport
    from mina.voice_capture import PostWakeCapture
    from mina.voice_client import SatelliteVoiceClient
finally:
    sys.path.remove(_satellite_src)


WAKE = b"\1\0" * 1280
SILENCE = b"\0\0" * 1280


class Account:
    def protect(self, key):
        return key

    def unprotect(self, protected):
        return protected


class Source:
    def __init__(self):
        self.frames = queue.Queue()

    def capture(self):
        try:
            return self.frames.get(timeout=0.1)
        except queue.Empty:
            return SILENCE

    def loss_count(self):
        return 0

    def speak(self):
        self.frames.put(WAKE)
        self.frames.put(WAKE)
        for _ in range(13):
            self.frames.put(SILENCE)


class Wake:
    def is_detected(self, audio):
        return audio == WAKE


class Vad:
    def is_speech(self, audio):
        return any(audio)


class Player:
    def __init__(self):
        self.events = asyncio.Queue()
        self.records = []

    async def start(self, identifier, rate, on_first_audio):
        await self.events.put(("start", identifier, rate))

    async def put(self, identifier, pcm):
        self.records.append((identifier, pcm))
        await self.events.put(("audio", identifier, pcm))

    def finish(self, identifier):
        self.events.put_nowait(("finish", identifier))

    async def stop(self):
        pass

    async def next(self, kind):
        while True:
            item = await asyncio.wait_for(self.events.get(), 4)
            if item[0] == kind:
                return item


def test_authenticated_simulated_satellite_conversation_and_recovery(monkeypatch, tmp_path, caplog):
    async def run():
        ready = asyncio.get_running_loop().create_future()
        authorized = tmp_path / "devices.json"
        authorized.write_text('["authorized"]', encoding="utf-8")
        peers = {}
        peer_lock = threading.Lock()
        cancelled = asyncio.Event()
        prompts = []
        account = Account()
        history_file = tmp_path / "history"

        def verify_peer(address, port, allowed):
            with peer_lock:
                if port not in peers:
                    peers[port] = "unknown" if not peers else "authorized"
                identifier = peers[port]
            if identifier not in allowed:
                raise tailscale.TailscaleError("Not authorized")
            return identifier

        class LocalServer:
            def __init__(self, handler, **kwargs):
                self._server = serve(handler, "127.0.0.1", 0, **kwargs)

            async def __aenter__(self):
                server = await self._server.__aenter__()
                ready.set_result(server.sockets[0].getsockname()[1])
                return server

            async def __aexit__(self, *args):
                return await self._server.__aexit__(*args)

        class Recognition:
            count = 0

            def transcribe(self, pcm):
                self.count += 1
                return f"pregunta privada {self.count}"

        class Model:
            async def stream(self, messages):
                prompts.append(messages)
                question = messages[-1]["content"]
                if question.endswith("1"):
                    try:
                        yield "Primera frase. "
                        await asyncio.Event().wait()
                    finally:
                        cancelled.set()
                elif question.endswith("4"):
                    raise ollama.OllamaError("private model failure")
                else:
                    yield "Resposta privada."

        class Synthesis:
            def synthesize(self, text):
                yield tts.SpeechChunk(16000, b"\x03\0")

        recognizer = Recognition()
        model = Model()
        synthesis = Synthesis()
        active = [pipeline.VoicePipeline(
            recognizer, model, synthesis, history.EncryptedHistory(history_file, account)
        )]

        async def handler(connection):
            await handle_voice_connection(connection, active[0])

        monkeypatch.setattr(tailscale, "local_address", lambda address: address)
        monkeypatch.setattr(tailscale, "authorize_peer", verify_peer)
        monkeypatch.setattr(
            listener, "serve", lambda handler, address, port, **kwargs: LocalServer(handler, **kwargs)
        )
        monkeypatch.setattr(listener, "_STATUS_INTERVAL_SECONDS", 60)
        route = secure_transport.Route("127.0.0.1", "127.0.0.1", "simulated-tunnel", socket.AF_INET)
        monkeypatch.setattr(secure_transport, "resolve_route", lambda *args: route)
        monkeypatch.setattr(secure_transport, "_MONITOR_SECONDS", 60)
        server = asyncio.create_task(listener.serve_voice("100.64.1.2", 8765, authorized, handler))

        async def make_client(url):
            source = Source()
            player = Player()
            client = SatelliteVoiceClient(
                source, PostWakeCapture(Wake(), Vad(), silence_seconds=1, max_seconds=2), player
            )
            transport = secure_transport.SecureVoiceTransport("central", 8765, "central")

            @asynccontextmanager
            async def simulated_tunnel():
                async with connect(url, proxy=None, logger=secure_transport._transport_logger) as connection:
                    yield connection, route

            monkeypatch.setattr(transport, "connect_once", simulated_tunnel)
            worker = asyncio.create_task(transport.run(client.run))
            return source, player, worker

        async def stop_client(worker):
            worker.cancel()
            with pytest.raises(asyncio.CancelledError):
                await asyncio.wait_for(worker, 4)

        try:
            port = await asyncio.wait_for(ready, 3)
            url = f"ws://127.0.0.1:{port}"
            with pytest.raises(InvalidStatus) as error:
                async with connect(url, proxy=None, logger=listener._transport_logger):
                    pass
            assert error.value.response.status_code == 403
            source, player, worker = await make_client(url)
            source.speak()
            first = (await player.next("audio"))[1]
            source.speak()
            await asyncio.wait_for(cancelled.wait(), 4)
            second = (await player.next("audio"))[1]
            assert second != first
            assert (await player.next("finish"))[1] == second
            assert all(identifier != first for identifier, _ in player.records[1:])
            await stop_client(worker)

            restored_store = history.EncryptedHistory(history_file, account)
            assert restored_store.snapshot().turns == (
                history.Turn("pregunta privada 2", "Resposta privada."),
            )
            active[0] = pipeline.VoicePipeline(recognizer, model, synthesis, restored_store)
            source, player, worker = await make_client(url)
            source.speak()
            await player.next("finish")
            assert prompts[-1][-3:] == [
                {"role": "user", "content": "pregunta privada 2"},
                {"role": "assistant", "content": "Resposta privada."},
                {"role": "user", "content": "pregunta privada 3"},
            ]
            source.speak()
            for _ in range(300):
                if "Central voice interaction failed: model_error" in caplog.text:
                    break
                await asyncio.sleep(0.01)
            assert "Central voice interaction failed: model_error" in caplog.text
            await stop_client(worker)
        finally:
            server.cancel()
            with pytest.raises(asyncio.CancelledError):
                await server

    caplog.set_level(logging.DEBUG)
    asyncio.run(run())
    assert "pregunta privada" not in caplog.text
    assert "Resposta privada" not in caplog.text
    assert "private model failure" not in caplog.text
    assert repr(WAKE) not in caplog.text
    assert repr(b"\x03\0") not in caplog.text
