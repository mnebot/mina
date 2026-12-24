import asyncio
from contextlib import asynccontextmanager
import logging
import socket

import pytest

from mina import secure_transport as transport


LOCAL = "100.64.1.2"
REMOTE = "100.64.1.3"


def install_route_fakes(monkeypatch, *, state="Running", identity="central", interface="tailscale0"):
    def command(program, *arguments):
        if program == "ip":
            return [{
                "ifname": interface,
                "flags": ["UP"],
                "linkinfo": {"info_kind": "tun"},
                "addr_info": [{"local": LOCAL}],
            }]
        if arguments[0] == "status":
            return {"BackendState": state, "Self": {"TailscaleIPs": [LOCAL]}}
        return {"Node": {"StableID": identity, "Addresses": [REMOTE + "/32"]}}

    monkeypatch.setattr(transport, "_command_json", command)
    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda *args, **kwargs: [
            (socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", (REMOTE, 9000))
        ],
    )


def test_route_requires_expected_tailscale_identity_and_tun_interface(monkeypatch) -> None:
    install_route_fakes(monkeypatch)
    assert transport.resolve_route("central", 9000, "central") == transport.Route(
        REMOTE, LOCAL, "tailscale0", socket.AF_INET
    )
    install_route_fakes(monkeypatch, identity="another-device")
    with pytest.raises(transport.SecureTransportError):
        transport.resolve_route("central", 9000, "central")
    install_route_fakes(monkeypatch, state="Stopped")
    with pytest.raises(transport.SecureTransportError):
        transport.resolve_route("central", 9000, "central")


def test_direct_wifi_destination_never_becomes_a_fallback(monkeypatch) -> None:
    install_route_fakes(monkeypatch)
    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda *args, **kwargs: [
            (socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", ("192.168.1.2", 9000))
        ],
    )
    with pytest.raises(transport.SecureTransportError):
        transport.resolve_route("central", 9000, "central")


def test_interface_change_is_detected(monkeypatch) -> None:
    install_route_fakes(monkeypatch)
    first = transport.resolve_route("central", 9000, "central")
    install_route_fakes(monkeypatch, interface="tailscale-new")
    second = transport.resolve_route("central", 9000, "central")
    assert first.interface == "tailscale0"
    assert second.interface == "tailscale-new"
    assert first != second


def test_connection_is_interface_bound_and_disables_proxy(monkeypatch) -> None:
    async def run() -> None:
        route = transport.Route(REMOTE, LOCAL, "tailscale0", socket.AF_INET)
        calls = []

        class FakeSocket:
            def __init__(self, *args):
                pass

            def setsockopt(self, *args):
                calls.append(("setsockopt", args))

            def bind(self, address):
                calls.append(("bind", address))

            def setblocking(self, value):
                calls.append(("blocking", value))

            def close(self):
                calls.append(("close",))

        async def socket_connect(sock, address):
            calls.append(("connect", address))

        @asynccontextmanager
        async def websocket_connect(uri, **kwargs):
            calls.append(("websocket", uri, kwargs))
            yield "websocket"

        monkeypatch.setattr(transport, "resolve_route", lambda *args: route)
        monkeypatch.setattr(socket, "SO_BINDTODEVICE", 25, raising=False)
        monkeypatch.setattr(socket, "socket", FakeSocket)
        monkeypatch.setattr(asyncio.get_running_loop(), "sock_connect", socket_connect)
        monkeypatch.setattr(transport, "connect", websocket_connect)
        client = transport.SecureVoiceTransport("central", 9000, "central")
        async with client.connect_once() as (websocket, checked_route):
            assert websocket == "websocket"
            assert checked_route == route
        assert calls[0] == ("setsockopt", (socket.SOL_SOCKET, 25, b"tailscale0\0"))
        assert ("bind", (LOCAL, 0)) in calls
        assert ("connect", (REMOTE, 9000)) in calls
        websocket_call = next(call for call in calls if call[0] == "websocket")
        assert websocket_call[2]["proxy"] is None
        assert websocket_call[2]["logger"] is transport._transport_logger
        assert calls[-1] == ("close",)

    asyncio.run(run())


def test_voice_transport_logger_redacts_audio_and_exception_details(caplog) -> None:
    caplog.set_level(logging.DEBUG, logger="mina.voice_transport")
    try:
        raise RuntimeError("private audio")
    except RuntimeError:
        transport._transport_logger.error("frame=%s", b"private audio", exc_info=True)
    assert "private audio" not in caplog.text
    assert "WebSocket transport diagnostic; details omitted" in caplog.text


def test_route_change_during_connect_never_starts_websocket(monkeypatch) -> None:
    async def run() -> None:
        routes = iter([
            transport.Route(REMOTE, LOCAL, "tailscale0", socket.AF_INET),
            transport.Route(REMOTE, LOCAL, "tailscale1", socket.AF_INET),
        ])
        calls = []

        class FakeSocket:
            def __init__(self, *args):
                pass

            def setsockopt(self, *args):
                pass

            def bind(self, address):
                pass

            def setblocking(self, value):
                pass

            def close(self):
                calls.append("closed")

        async def socket_connect(sock, address):
            pass

        monkeypatch.setattr(transport, "resolve_route", lambda *args: next(routes))
        monkeypatch.setattr(socket, "SO_BINDTODEVICE", 25, raising=False)
        monkeypatch.setattr(socket, "socket", FakeSocket)
        monkeypatch.setattr(asyncio.get_running_loop(), "sock_connect", socket_connect)
        monkeypatch.setattr(transport, "connect", lambda *args, **kwargs: pytest.fail("Unsafe connect"))
        client = transport.SecureVoiceTransport("central", 9000, "central")
        with pytest.raises(transport.SecureTransportError, match="route changed"):
            async with client.connect_once():
                pass
        assert calls == ["closed"]

    asyncio.run(run())


def test_interface_binding_failure_never_falls_back(monkeypatch) -> None:
    async def run() -> None:
        route = transport.Route(REMOTE, LOCAL, "tailscale0", socket.AF_INET)
        calls = []

        class FakeSocket:
            def __init__(self, *args):
                pass

            def setsockopt(self, *args):
                raise PermissionError("interface binding denied")

            def close(self):
                calls.append("closed")

        monkeypatch.setattr(transport, "resolve_route", lambda *args: route)
        monkeypatch.setattr(socket, "SO_BINDTODEVICE", 25, raising=False)
        monkeypatch.setattr(socket, "socket", FakeSocket)
        monkeypatch.setattr(transport, "connect", lambda *args, **kwargs: pytest.fail("Unsafe connect"))
        with pytest.raises(PermissionError):
            async with transport.SecureVoiceTransport("central", 9000, "central").connect_once():
                pass
        assert calls == ["closed"]

    asyncio.run(run())


def test_failure_retries_without_falling_back(monkeypatch, caplog) -> None:
    async def run() -> None:
        attempts = []
        route = transport.Route(REMOTE, LOCAL, "tailscale0", socket.AF_INET)

        class Done(Exception):
            pass

        @asynccontextmanager
        async def connect_once():
            attempts.append("tailscale")
            if len(attempts) == 1:
                raise transport.SecureTransportError("unavailable")
            yield "websocket", route

        async def handler(websocket):
            assert websocket == "websocket"
            raise Done()

        client = transport.SecureVoiceTransport("central", 9000, "central")
        monkeypatch.setattr(client, "connect_once", connect_once)
        monkeypatch.setattr(transport, "_RETRY_SECONDS", 0.01)
        with pytest.raises(Done):
            await asyncio.wait_for(client.run(handler), 2)
        assert attempts == ["tailscale", "tailscale"]
        assert "Secure voice transport unavailable" in caplog.text

    asyncio.run(run())


def test_interface_change_cancels_active_connection_and_reconnects(monkeypatch) -> None:
    async def run() -> None:
        attempts = []
        cancelled = []
        route = transport.Route(REMOTE, LOCAL, "tailscale0", socket.AF_INET)
        changed = transport.Route(REMOTE, LOCAL, "tailscale1", socket.AF_INET)

        class Done(Exception):
            pass

        @asynccontextmanager
        async def connect_once():
            attempts.append("tailscale")
            yield "websocket", route

        async def handler(websocket):
            if len(attempts) > 1:
                raise Done()
            try:
                await asyncio.Event().wait()
            finally:
                cancelled.append(True)

        client = transport.SecureVoiceTransport("central", 9000, "central")
        monkeypatch.setattr(client, "connect_once", connect_once)
        monkeypatch.setattr(transport, "resolve_route", lambda *args: changed)
        monkeypatch.setattr(transport, "_MONITOR_SECONDS", 0.01)
        monkeypatch.setattr(transport, "_RETRY_SECONDS", 0.01)
        with pytest.raises(Done):
            await asyncio.wait_for(client.run(handler), 2)
        assert cancelled == [True]
        assert attempts == ["tailscale", "tailscale"]

    asyncio.run(run())


def test_tailscale_loss_cancels_active_connection_before_reconnecting(monkeypatch) -> None:
    async def run() -> None:
        attempts = []
        cancelled = []
        route = transport.Route(REMOTE, LOCAL, "tailscale0", socket.AF_INET)

        class Done(Exception):
            pass

        @asynccontextmanager
        async def connect_once():
            attempts.append("tailscale")
            yield "websocket", route

        def disconnected(*args):
            raise transport.SecureTransportError("Tailscale stopped")

        async def handler(websocket):
            if len(attempts) > 1:
                raise Done()
            try:
                await asyncio.Event().wait()
            finally:
                cancelled.append(True)

        client = transport.SecureVoiceTransport("central", 9000, "central")
        monkeypatch.setattr(client, "connect_once", connect_once)
        monkeypatch.setattr(transport, "resolve_route", disconnected)
        monkeypatch.setattr(transport, "_MONITOR_SECONDS", 0.01)
        monkeypatch.setattr(transport, "_RETRY_SECONDS", 0.01)
        with pytest.raises(Done):
            await asyncio.wait_for(client.run(handler), 2)
        assert cancelled == [True]
        assert attempts == ["tailscale", "tailscale"]

    asyncio.run(run())
