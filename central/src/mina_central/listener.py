"""Tailscale-only listener; Windows firewall restrictions remain mandatory."""

import asyncio
from collections.abc import Awaitable, Callable
import logging
from pathlib import Path

from websockets.asyncio.server import ServerConnection, serve

from mina_central import tailscale
from mina_central.authentication import AuthenticatedConnection, authenticate_handshake
from mina_central.authorization import DeviceAuthorization, load_allowlist


_STATUS_INTERVAL_SECONDS = 2


# WebSocket DEBUG logs otherwise include frame payloads, including PCM audio.
class _RedactTransportLog(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.msg = "WebSocket transport diagnostic; details omitted"
        record.args = ()
        record.exc_info = None
        record.exc_text = None
        record.stack_info = None
        return True


_transport_logger = logging.getLogger("mina_central.voice_transport")
_transport_logger.addFilter(_RedactTransportLog())


async def serve_voice(
    address: str,
    port: int,
    allowlist_file: Path,
    handler: Callable[[AuthenticatedConnection], Awaitable[None]],
) -> None:
    if isinstance(port, bool) or not 1 <= port <= 65535:
        raise ValueError("A valid listener port is required")
    devices = DeviceAuthorization(await asyncio.to_thread(load_allowlist, allowlist_file))
    authenticate = authenticate_handshake(devices)
    bind_address = await asyncio.to_thread(tailscale.local_address, address)

    async def handle(connection: ServerConnection) -> None:
        if not isinstance(connection, AuthenticatedConnection) or connection.device_id is None:
            await connection.close(code=1008, reason="Unauthorized")
            return
        identifier = connection.device_id
        if not devices.register(identifier, connection):
            await connection.close(code=1008, reason="Unauthorized")
            return
        try:
            await handler(connection)
        finally:
            devices.unregister(identifier, connection)

    async with serve(
        handle,
        bind_address,
        port,
        create_connection=AuthenticatedConnection,
        process_request=authenticate,
        compression=None,
        max_size=32000,
        max_queue=4,
        logger=_transport_logger,
    ):
        while True:
            await asyncio.sleep(_STATUS_INTERVAL_SECONDS)
            await asyncio.to_thread(tailscale.local_address, bind_address)
            allowed = await asyncio.to_thread(load_allowlist, allowlist_file)
            await devices.replace(allowed)
            await devices.revalidate()
