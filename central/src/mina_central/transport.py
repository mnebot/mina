"""Transfer voice-session messages over an already authorized WebSocket."""

import asyncio
import json

from websockets.asyncio.server import ServerConnection
from websockets.exceptions import ConnectionClosed

from mina_central.session import SessionClosed, SessionFault, VoiceSession


async def run_session(connection: ServerConnection, session: VoiceSession) -> None:
    send_lock = asyncio.Lock()
    error_started = False
    error_sent = asyncio.Event()

    async def receive() -> None:
        nonlocal error_started
        try:
            async for message in connection:
                if isinstance(message, str):
                    session.receive_text(message)
                else:
                    session.receive_binary(message)
        except SessionFault as error:
            error_started = True
            try:
                if error.interaction_id is not None:
                    control = {
                        "version": 1,
                        "type": "interaction.error",
                        "interaction_id": error.interaction_id,
                        "code": error.code,
                    }
                    try:
                        async with send_lock:
                            await connection.send(json.dumps(control))
                    except ConnectionClosed:
                        pass
            finally:
                error_sent.set()
            await connection.close(code=1008, reason="Invalid voice message")
        except (ConnectionClosed, SessionClosed):
            pass
        finally:
            session.close()

    async def send() -> None:
        try:
            while True:
                frame = await session.next_output()
                async with send_lock:
                    if not session.can_send(frame):
                        continue
                    await connection.send(json.dumps(frame.control))
                    if frame.pcm is not None:
                        await connection.send(frame.pcm)
        except SessionClosed:
            if error_started:
                await error_sent.wait()
            await connection.close()
        except ConnectionClosed:
            await connection.close()

    async with asyncio.TaskGroup() as tasks:
        tasks.create_task(receive())
        tasks.create_task(send())
