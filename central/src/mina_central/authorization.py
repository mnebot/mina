"""Device allowlist and revocation of active satellite connections."""

import asyncio
import json
from pathlib import Path

from websockets.asyncio.server import ServerConnection
from websockets.exceptions import ConnectionClosed

from mina_central import tailscale


_MAX_ALLOWLIST_BYTES = 65536


class AuthorizationConfigError(RuntimeError):
    pass


def load_allowlist(path: Path) -> frozenset[str]:
    try:
        with path.open("rb") as stream:
            data = stream.read(_MAX_ALLOWLIST_BYTES + 1)
        if len(data) > _MAX_ALLOWLIST_BYTES:
            raise AuthorizationConfigError("Device authorization file is too large")
        value = json.loads(data)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise AuthorizationConfigError("Cannot read device authorization file") from error
    if (
        not isinstance(value, list)
        or any(not isinstance(item, str) or not item or item != item.strip() for item in value)
        or len(set(value)) != len(value)
    ):
        raise AuthorizationConfigError("Device authorization file must contain unique device IDs")
    return frozenset(value)


class DeviceAuthorization:
    def __init__(self, allowed: frozenset[str]) -> None:
        self._allowed = allowed
        self._connections: dict[str, set[ServerConnection]] = {}

    def snapshot(self) -> frozenset[str]:
        return self._allowed

    def register(self, identifier: str, connection: ServerConnection) -> bool:
        if identifier not in self._allowed:
            return False
        self._connections.setdefault(identifier, set()).add(connection)
        return True

    def unregister(self, identifier: str, connection: ServerConnection) -> None:
        connections = self._connections.get(identifier)
        if connections is None:
            return
        connections.discard(connection)
        if not connections:
            del self._connections[identifier]

    async def replace(self, allowed: frozenset[str]) -> None:
        self._allowed = allowed
        revoked = [
            connection
            for identifier, connections in self._connections.items()
            if identifier not in allowed
            for connection in connections
        ]

        await asyncio.gather(*(self._disconnect(connection) for connection in revoked))

    async def revalidate(self) -> None:
        sessions = [
            (identifier, connection)
            for identifier, connections in self._connections.items()
            for connection in connections
        ]

        async def check(identifier: str, connection: ServerConnection) -> None:
            remote = connection.remote_address
            if (
                not isinstance(remote, tuple)
                or len(remote) < 2
                or not isinstance(remote[0], str)
                or not isinstance(remote[1], int)
            ):
                await self._disconnect(connection)
                return
            try:
                identity = await asyncio.to_thread(
                    tailscale.authorize_peer, remote[0], remote[1], self._allowed
                )
            except tailscale.TailscaleError:
                await self._disconnect(connection)
                return
            if identity != identifier or identifier not in self._allowed:
                await self._disconnect(connection)

        await asyncio.gather(*(check(identifier, connection) for identifier, connection in sessions))

    @staticmethod
    async def _disconnect(connection: ServerConnection) -> None:
        try:
            await connection.close(code=1008, reason="Device authorization removed")
        except ConnectionClosed:
            return
