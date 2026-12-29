import asyncio
from contextlib import asynccontextmanager

import pytest

from mina import lan_benchmark_transport as transport
from mina.transport_logging import transport_logger


@pytest.mark.parametrize("address", ["0.0.0.0", "::", "127.0.0.1", "100.64.1.2", "8.8.8.8", "central.local"])
def test_lan_benchmark_requires_private_ip_literal(address):
    with pytest.raises(ValueError, match="private network IP"):
        transport.LanBenchmarkVoiceTransport(address, 9000)


def test_direct_connection_uses_configured_address_and_no_proxy(monkeypatch):
    async def run():
        calls = []

        @asynccontextmanager
        async def fake_connect(uri, **kwargs):
            calls.append((uri, kwargs))
            yield "websocket"

        monkeypatch.setattr(transport, "connect", fake_connect)
        client = transport.LanBenchmarkVoiceTransport("192.168.1.20", 9000)
        async with client.connect_once() as websocket:
            assert websocket == "websocket"

        uri, options = calls[0]
        assert uri == "ws://192.168.1.20:9000"
        assert options["proxy"] is None
        assert options["compression"] is None
        assert options["logger"] is transport_logger

    asyncio.run(run())


def test_ipv6_direct_connection_uses_bracketed_literal(monkeypatch):
    async def run():
        calls = []

        @asynccontextmanager
        async def fake_connect(uri, **kwargs):
            calls.append(uri)
            yield "websocket"

        monkeypatch.setattr(transport, "connect", fake_connect)
        client = transport.LanBenchmarkVoiceTransport("fd12:3456::20", 9000)
        async with client.connect_once():
            pass
        assert calls == ["ws://[fd12:3456::20]:9000"]

    asyncio.run(run())


def test_direct_transport_retries_only_direct_mode_without_fallback(monkeypatch):
    async def run():
        attempts = []

        class Stop(Exception):
            pass

        @asynccontextmanager
        async def connect_once():
            attempts.append("lan")
            if len(attempts) == 1:
                raise transport.LanBenchmarkTransportError("unavailable")
            yield "websocket"

        async def handler(websocket):
            assert websocket == "websocket"
            raise Stop()

        client = transport.LanBenchmarkVoiceTransport("192.168.1.20", 9000)
        monkeypatch.setattr(client, "connect_once", connect_once)
        monkeypatch.setattr(transport, "_RETRY_SECONDS", 0)
        with pytest.raises(Stop):
            await client.run(handler)
        assert attempts == ["lan", "lan"]

    asyncio.run(run())
