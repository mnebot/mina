"""Tailscale-bound satellite connections to an individually authorized central."""

import asyncio
from collections.abc import AsyncGenerator, Awaitable, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass
import ipaddress
import json
import logging
import shutil
import socket
import subprocess

from websockets.asyncio.client import ClientConnection, connect
from websockets.exceptions import WebSocketException


logger = logging.getLogger(__name__)
_NETWORKS = (
    ipaddress.ip_network("100.64.0.0/10"),
    ipaddress.ip_network("fd7a:115c:a1e0::/48"),
)
_RETRY_SECONDS = 2
_MONITOR_SECONDS = 2


# WebSocket DEBUG logs otherwise include frame payloads, including PCM audio.
class _RedactTransportLog(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.msg = "WebSocket transport diagnostic; details omitted"
        record.args = ()
        record.exc_info = None
        record.exc_text = None
        record.stack_info = None
        return True


_transport_logger = logging.getLogger("mina.voice_transport")
_transport_logger.addFilter(_RedactTransportLog())


class SecureTransportError(RuntimeError):
    pass


@dataclass(frozen=True)
class Route:
    remote: str
    local: str
    interface: str
    family: int


def _command_json(program: str, *arguments: str) -> object:
    executable = shutil.which(program)
    if executable is None:
        raise SecureTransportError(f"Required program is unavailable: {program}")
    try:
        result = subprocess.run(
            [executable, *arguments],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        if result.returncode:
            raise SecureTransportError(f"{program} lookup failed")
        return json.loads(result.stdout)
    except (OSError, subprocess.TimeoutExpired, ValueError) as error:
        raise SecureTransportError(f"{program} lookup failed") from error


def _tailnet_address(value: str) -> ipaddress.IPv4Address | ipaddress.IPv6Address:
    try:
        address = ipaddress.ip_address(value)
    except ValueError as error:
        raise SecureTransportError("Invalid Tailscale address") from error
    if getattr(address, "scope_id", None) is not None or not any(
        address in network for network in _NETWORKS
    ):
        raise SecureTransportError("Address is not a Tailscale device address")
    return address


def _central_matches(address: str, expected_id: str) -> bool:
    result = _command_json("tailscale", "whois", "--json", address)
    if not isinstance(result, dict) or not isinstance(result.get("Node"), dict):
        raise SecureTransportError("Tailscale did not identify the central device")
    node = result["Node"]
    if node.get("StableID") != expected_id or not isinstance(node.get("Addresses"), list):
        return False
    for candidate in node["Addresses"]:
        if not isinstance(candidate, str):
            raise SecureTransportError("Tailscale returned invalid device addresses")
        try:
            interface = ipaddress.ip_interface(candidate)
        except ValueError as error:
            raise SecureTransportError("Tailscale returned invalid device addresses") from error
        if str(interface.ip) == address and interface.network.prefixlen == interface.max_prefixlen:
            return True
    return False


def resolve_route(host: str, port: int, expected_id: str) -> Route:
    if (
        not host
        or not expected_id
        or expected_id != expected_id.strip()
        or isinstance(port, bool)
        or not 1 <= port <= 65535
    ):
        raise SecureTransportError("Central endpoint and device ID must be configured")
    status = _command_json("tailscale", "status", "--json")
    if not isinstance(status, dict) or status.get("BackendState") != "Running":
        raise SecureTransportError("Tailscale is unavailable")
    own = status.get("Self")
    if not isinstance(own, dict) or not isinstance(own.get("TailscaleIPs"), list):
        raise SecureTransportError("Tailscale did not provide local device addresses")
    interfaces = _command_json("ip", "-j", "-d", "address", "show")
    if not isinstance(interfaces, list):
        raise SecureTransportError("Cannot identify the Tailscale interface")

    local_routes = []
    for value in own["TailscaleIPs"]:
        if not isinstance(value, str):
            raise SecureTransportError("Tailscale returned an invalid local address")
        local = _tailnet_address(value)
        for item in interfaces:
            if not isinstance(item, dict):
                raise SecureTransportError("Cannot identify the Tailscale interface")
            info = item.get("linkinfo")
            addresses = item.get("addr_info")
            flags = item.get("flags")
            if (
                isinstance(info, dict)
                and info.get("info_kind") == "tun"
                and isinstance(item.get("ifname"), str)
                and isinstance(flags, list)
                and "UP" in flags
                and isinstance(addresses, list)
                and any(isinstance(entry, dict) and entry.get("local") == str(local) for entry in addresses)
            ):
                local_routes.append((local, item["ifname"]))
    try:
        results = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM, proto=socket.IPPROTO_TCP)
    except OSError as error:
        raise SecureTransportError("Cannot resolve the central endpoint") from error
    for family, _, _, _, sockaddr in results:
        try:
            remote = _tailnet_address(sockaddr[0])
        except SecureTransportError:
            continue
        if not _central_matches(str(remote), expected_id):
            continue
        matches = [(local, name) for local, name in local_routes if local.version == remote.version]
        if len(matches) == 1:
            return Route(str(remote), str(matches[0][0]), matches[0][1], family)
    raise SecureTransportError("Authorized central device or Tailscale interface unavailable")


class SecureVoiceTransport:
    def __init__(self, host: str, port: int, central_device_id: str) -> None:
        self.host = host
        self.port = port
        self.central_device_id = central_device_id

    @asynccontextmanager
    async def connect_once(self) -> AsyncGenerator[tuple[ClientConnection, Route], None]:
        route = await asyncio.to_thread(
            resolve_route, self.host, self.port, self.central_device_id
        )
        bind_to_device = getattr(socket, "SO_BINDTODEVICE", None)
        if bind_to_device is None:
            raise SecureTransportError("Binding to the Tailscale interface is unavailable")
        sock = socket.socket(route.family, socket.SOCK_STREAM)
        try:
            sock.setsockopt(socket.SOL_SOCKET, bind_to_device, route.interface.encode() + b"\0")
            sock.bind((route.local, 0))
            sock.setblocking(False)
            await asyncio.wait_for(
                asyncio.get_running_loop().sock_connect(sock, (route.remote, self.port)),
                timeout=10,
            )
            current = await asyncio.to_thread(
                resolve_route, self.host, self.port, self.central_device_id
            )
            if current != route:
                raise SecureTransportError("Tailscale route changed during connection")
            host = f"[{route.remote}]" if route.family == socket.AF_INET6 else route.remote
            async with connect(
                f"ws://{host}:{self.port}",
                sock=sock,
                proxy=None,
                compression=None,
                max_size=32000,
                max_queue=4,
                logger=_transport_logger,
            ) as websocket:
                yield websocket, route
        finally:
            sock.close()

    async def run(self, handler: Callable[[ClientConnection], Awaitable[None]]) -> None:
        while True:
            try:
                async with self.connect_once() as (websocket, route):
                    async def monitor() -> None:
                        while True:
                            await asyncio.sleep(_MONITOR_SECONDS)
                            current = await asyncio.to_thread(
                                resolve_route, self.host, self.port, self.central_device_id
                            )
                            if current != route:
                                raise SecureTransportError("Tailscale route or identity changed")

                    handler_task = asyncio.create_task(handler(websocket))
                    monitor_task = asyncio.create_task(monitor())
                    try:
                        done, _ = await asyncio.wait(
                            (handler_task, monitor_task), return_when=asyncio.FIRST_COMPLETED
                        )
                        for task in done:
                            task.result()
                    finally:
                        for task in (handler_task, monitor_task):
                            if not task.done():
                                task.cancel()
                        await asyncio.gather(handler_task, monitor_task, return_exceptions=True)
            except (SecureTransportError, OSError, TimeoutError, WebSocketException):
                logger.warning("Secure voice transport unavailable; retrying")
            else:
                logger.warning("Secure voice connection ended; reconnecting")
            await asyncio.sleep(_RETRY_SECONDS)
