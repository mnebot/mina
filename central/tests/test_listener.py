import asyncio
import logging
import threading

import pytest
from websockets.asyncio.client import connect
from websockets.asyncio.server import serve
from websockets.exceptions import InvalidStatus

from mina_central import authorization, listener, tailscale


def test_listener_uses_only_verified_address_and_stops_when_tailscale_disappears(
    monkeypatch, tmp_path
) -> None:
    async def run() -> None:
        checks = []
        settings = {}

        def verify(address):
            checks.append(address)
            if len(checks) > 1:
                raise tailscale.TailscaleError("unavailable")
            return address

        class FakeServer:
            async def __aenter__(self):
                settings["started"] = True
                return self

            async def __aexit__(self, *args):
                settings["stopped"] = True

        def fake_serve(handler, address, port, **kwargs):
            settings.update({"address": address, "port": port, **kwargs})
            return FakeServer()

        async def handler(connection):
            raise AssertionError("Unexpected client")

        monkeypatch.setattr(tailscale, "local_address", verify)
        monkeypatch.setattr(listener, "serve", fake_serve)
        monkeypatch.setattr(listener, "_STATUS_INTERVAL_SECONDS", 0)
        path = tmp_path / "devices.json"
        path.write_text('["device-one"]', encoding="utf-8")
        with pytest.raises(tailscale.TailscaleError):
            await listener.serve_voice(
                "100.64.1.2", 9000, path, handler
            )
        assert checks == ["100.64.1.2", "100.64.1.2"]
        assert settings["address"] == "100.64.1.2"
        assert settings["port"] == 9000
        assert settings["started"] and settings["stopped"]
        assert settings["max_size"] == 32000
        assert settings["compression"] is None

    asyncio.run(run())


def test_listener_does_not_start_with_missing_authorization_file(monkeypatch, tmp_path) -> None:
    async def run() -> None:
        async def handler(connection):
            raise AssertionError("Unexpected client")

        monkeypatch.setattr(
            tailscale, "local_address", lambda address: pytest.fail("Unexpected lookup")
        )
        with pytest.raises(authorization.AuthorizationConfigError):
            await listener.serve_voice("100.64.1.2", 9000, tmp_path / "missing.json", handler)

    asyncio.run(run())


def test_lan_benchmark_listener_binds_only_the_selected_address(monkeypatch):
    async def run() -> None:
        settings = {}
        ready = asyncio.get_running_loop().create_future()

        class FakeServer:
            async def __aenter__(self):
                ready.set_result(True)
                return self

            async def __aexit__(self, *args):
                settings["stopped"] = True

        def fake_serve(handler, address, port, **kwargs):
            settings.update({"handler": handler, "address": address, "port": port, **kwargs})
            return FakeServer()

        async def handler(connection):
            pass

        monkeypatch.setattr(listener, "serve", fake_serve)
        monkeypatch.setattr(
            tailscale, "local_address", lambda *_: pytest.fail("Unexpected Tailscale lookup")
        )
        task = asyncio.create_task(
            listener.serve_lan_benchmark("192.168.1.20", 9000, handler)
        )
        try:
            await asyncio.wait_for(ready, 2)
            assert settings["address"] == "192.168.1.20"
            assert settings["port"] == 9000
            assert settings["compression"] is None
            assert "create_connection" not in settings
            assert "process_request" not in settings
        finally:
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
        assert settings["stopped"]

    asyncio.run(run())


@pytest.mark.parametrize("address", ["0.0.0.0", "::", "127.0.0.1", "100.64.1.2", "8.8.8.8"])
def test_lan_benchmark_listener_rejects_non_test_addresses(monkeypatch, address):
    monkeypatch.setattr(listener, "serve", lambda *args, **kwargs: pytest.fail("Unexpected bind"))

    async def handler(connection):
        pass

    with pytest.raises(ValueError, match="private network IP"):
        asyncio.run(listener.serve_lan_benchmark(address, 9000, handler))


def test_listener_revocation_isolated_between_simulated_devices(monkeypatch, tmp_path, caplog) -> None:
    caplog.set_level(logging.DEBUG, logger="mina_central.voice_transport")
    caplog.set_level(logging.WARNING, logger="websockets.client")

    async def run() -> None:
        path = tmp_path / "devices.json"
        path.write_text('["first","second"]', encoding="utf-8")
        ready = asyncio.get_running_loop().create_future()
        peers = {}
        assigned = iter(("first", "second", "first"))
        lock = threading.Lock()

        def verify_peer(address, port, allowed):
            with lock:
                if port not in peers:
                    peers[port] = next(assigned)
                identifier = peers[port]
            if identifier not in allowed:
                raise tailscale.TailscaleError("not allowed")
            return identifier

        class LocalServer:
            def __init__(self, handler, **kwargs):
                self._server = serve(handler, "127.0.0.1", 0, **kwargs)

            async def __aenter__(self):
                server = await self._server.__aenter__()
                ready.set_result(server.sockets[0].getsockname()[1])
                return server

            async def __aexit__(self, *args):
                return await self._server.__aexit__(*args)

        async def handler(connection):
            async for message in connection:
                await connection.send(message)

        monkeypatch.setattr(tailscale, "local_address", lambda address: address)
        monkeypatch.setattr(tailscale, "authorize_peer", verify_peer)
        monkeypatch.setattr(
            listener, "serve", lambda handler, address, port, **kwargs: LocalServer(handler, **kwargs)
        )
        monkeypatch.setattr(listener, "_STATUS_INTERVAL_SECONDS", 0.02)
        server_task = asyncio.create_task(
            listener.serve_voice("100.64.1.2", 9000, path, handler)
        )
        try:
            port = await asyncio.wait_for(ready, 2)
            url = f"ws://127.0.0.1:{port}"
            async with connect(url, proxy=None) as first, connect(url, proxy=None) as second:
                replacement = tmp_path / "replacement.json"
                replacement.write_text('["second"]', encoding="utf-8")
                replacement.replace(path)
                await asyncio.wait_for(first.wait_closed(), 2)
                assert first.close_code == 1008
                await second.send("still connected")
                assert await second.recv() == "still connected"
                await second.send(b"private audio")
                assert await second.recv() == b"private audio"
                with pytest.raises(InvalidStatus) as error:
                    async with connect(url, proxy=None):
                        pass
                assert error.value.response.status_code == 403
        finally:
            server_task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await server_task

    asyncio.run(run())
    assert "private audio" not in caplog.text
    records = [record for record in caplog.records if record.name == "mina_central.voice_transport"]
    assert records
    assert all(record.getMessage() == "WebSocket transport diagnostic; details omitted" for record in records)


def test_voice_transport_logger_redacts_audio_and_exception_details(caplog) -> None:
    caplog.set_level(logging.DEBUG, logger="mina_central.voice_transport")
    try:
        raise RuntimeError("private audio")
    except RuntimeError:
        listener._transport_logger.error("frame=%s", b"private audio", exc_info=True)
    assert "private audio" not in caplog.text
    assert "WebSocket transport diagnostic; details omitted" in caplog.text
