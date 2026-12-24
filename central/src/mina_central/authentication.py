"""Authenticate WebSocket peers before accepting the opening handshake.

The listener also requires a firewall restricted to the Tailscale interface:
an IP-to-device lookup alone does not establish how traffic reached the host.
"""

import asyncio
from collections.abc import Awaitable, Callable
from http import HTTPStatus

from websockets.asyncio.server import ServerConnection
from websockets.http11 import Request, Response

from mina_central import tailscale
from mina_central.authorization import DeviceAuthorization


class AuthenticatedConnection(ServerConnection):
    device_id: str | None = None


def authenticate_handshake(
    devices: DeviceAuthorization,
) -> Callable[[ServerConnection, Request], Awaitable[Response | None]]:
    async def process_request(
        connection: ServerConnection, _request: Request
    ) -> Response | None:
        if not isinstance(connection, AuthenticatedConnection):
            return connection.respond(HTTPStatus.FORBIDDEN, "Forbidden\n")
        remote = connection.remote_address
        if (
            not isinstance(remote, tuple)
            or len(remote) < 2
            or not isinstance(remote[0], str)
            or not isinstance(remote[1], int)
        ):
            return connection.respond(HTTPStatus.FORBIDDEN, "Forbidden\n")
        try:
            allowed = devices.snapshot()
            if not allowed:
                return connection.respond(HTTPStatus.FORBIDDEN, "Forbidden\n")
            identity = await asyncio.to_thread(
                tailscale.authorize_peer, remote[0], remote[1], allowed
            )
        except tailscale.TailscaleError:
            return connection.respond(HTTPStatus.FORBIDDEN, "Forbidden\n")
        if identity not in devices.snapshot():
            return connection.respond(HTTPStatus.FORBIDDEN, "Forbidden\n")
        connection.device_id = identity
        return None

    return process_request
