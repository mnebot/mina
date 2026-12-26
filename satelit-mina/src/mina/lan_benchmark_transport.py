"""Direct, unauthenticated WebSocket transport for isolated LAN benchmarks."""

import asyncio
from collections.abc import AsyncGenerator, Awaitable, Callable
from contextlib import asynccontextmanager
import ipaddress
import logging

from websockets.asyncio.client import ClientConnection, connect
from websockets.exceptions import WebSocketException

from mina.transport_logging import transport_logger


logger = logging.getLogger(__name__)
_RETRY_SECONDS = 2
_LAN_BENCHMARK_NETWORKS = (
    ipaddress.ip_network("10.0.0.0/8"),
    ipaddress.ip_network("172.16.0.0/12"),
    ipaddress.ip_network("192.168.0.0/16"),
    ipaddress.ip_network("fc00::/7"),
)


class LanBenchmarkTransportError(RuntimeError):
    pass


def validate_lan_benchmark_address(address: str) -> str:
    try:
        parsed = ipaddress.ip_address(address)
    except ValueError:
        raise ValueError("LAN benchmark address must be a private network IP address") from None
    if getattr(parsed, "scope_id", None) is not None or not any(
        parsed in network for network in _LAN_BENCHMARK_NETWORKS
    ):
        raise ValueError("LAN benchmark address must be a private network IP address")
    return str(parsed)


class LanBenchmarkVoiceTransport:
    def __init__(self, host: str, port: int) -> None:
        if isinstance(port, bool) or not 1 <= port <= 65535:
            raise ValueError("A valid central port is required")
        self.host = validate_lan_benchmark_address(host)
        self.port = port

    @asynccontextmanager
    async def connect_once(self) -> AsyncGenerator[ClientConnection, None]:
        host = f"[{self.host}]" if ":" in self.host else self.host
        async with connect(
            f"ws://{host}:{self.port}",
            open_timeout=10,
            proxy=None,
            compression=None,
            max_size=32000,
            max_queue=4,
            logger=transport_logger,
        ) as websocket:
            yield websocket

    async def run(self, handler: Callable[[ClientConnection], Awaitable[None]]) -> None:
        while True:
            try:
                async with self.connect_once() as websocket:
                    await handler(websocket)
            except (
                LanBenchmarkTransportError, OSError, TimeoutError, WebSocketException,
            ):
                logger.warning("LAN benchmark voice transport unavailable; retrying")
            else:
                logger.warning("LAN benchmark voice connection ended; reconnecting")
            await asyncio.sleep(_RETRY_SECONDS)
