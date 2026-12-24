import asyncio
import json
import logging

from websockets.asyncio.client import connect
from websockets.asyncio.server import serve

from mina_central import history, listener, pipeline, tts
from mina_central.voice_connection import handle_voice_connection


ID = "550e8400-e29b-41d4-a716-446655440000"


class Account:
    def protect(self, key):
        return key

    def unprotect(self, protected):
        return protected


def test_simulated_websocket_voice_conversation_and_privacy(tmp_path, caplog):
    caplog.set_level(logging.DEBUG, logger="mina_central.voice_transport")

    async def run():
        class Recognition:
            def transcribe(self, pcm):
                assert pcm == b"\x01\x02"
                return "pregunta privada"

        class Model:
            async def stream(self, messages):
                assert messages[-1]["content"] == "pregunta privada"
                yield "resposta privada."

        class Synthesis:
            def synthesize(self, text):
                yield tts.SpeechChunk(22050, b"\x03\x04")

        store = history.EncryptedHistory(tmp_path / "history", Account())
        voice = pipeline.VoicePipeline(Recognition(), Model(), Synthesis(), store)

        async def handler(connection):
            await handle_voice_connection(connection, voice)

        def control(kind, **fields):
            return json.dumps({"version": 1, "type": kind, "interaction_id": ID, **fields})

        async with serve(handler, "127.0.0.1", 0, logger=listener._transport_logger) as server:
            port = server.sockets[0].getsockname()[1]
            async with connect(
                f"ws://127.0.0.1:{port}", proxy=None, logger=listener._transport_logger
            ) as client:
                await client.send(control("interaction.start"))
                await client.send(control(
                    "audio.chunk", stream="input", sequence=0, byte_length=2
                ))
                await client.send(b"\x01\x02")
                await client.send(control("input.end"))
                assert json.loads(await asyncio.wait_for(client.recv(), 2))["type"] == "audio.output.start"
                assert json.loads(await asyncio.wait_for(client.recv(), 2))["type"] == "audio.chunk"
                assert await asyncio.wait_for(client.recv(), 2) == b"\x03\x04"
                assert json.loads(await asyncio.wait_for(client.recv(), 2))["type"] == "response.end"
        assert store.snapshot().turns == (history.Turn("pregunta privada", "resposta privada."),)

    asyncio.run(run())
    assert "pregunta privada" not in caplog.text
    assert "resposta privada" not in caplog.text
