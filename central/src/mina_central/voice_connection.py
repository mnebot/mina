"""Run a voice pipeline on a connection already authenticated by the listener."""

import asyncio

from websockets.asyncio.server import ServerConnection

from mina_central.pipeline import VoicePipeline
from mina_central.session import VoiceSession
from mina_central.transport import run_session


async def handle_voice_connection(connection: ServerConnection, pipeline: VoicePipeline) -> None:
    session = VoiceSession()
    async with asyncio.TaskGroup() as tasks:
        tasks.create_task(run_session(connection, session))
        tasks.create_task(pipeline.run(session))
