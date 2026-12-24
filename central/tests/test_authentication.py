import asyncio
from http import HTTPStatus
import threading
from types import SimpleNamespace

import pytest
from websockets.asyncio.client import connect
from websockets.asyncio.server import serve
from websockets.exceptions import InvalidStatus

from mina_central import authentication, tailscale
from mina_central.authorization import DeviceAuthorization


class FakeConnection(authentication.AuthenticatedConnection):
    def __init__(self, address):
        self._remote_address = address
        self.device_id = None

    @property
    def remote_address(self):
        return self._remote_address

    def respond(self, status, body):
        return SimpleNamespace(status=status, body=body)


def test_authorized_device_is_identified_before_handshake(monkeypatch) -> None:
    calls = []

    def authorize(address, port, allowed):
        calls.append((address, port, allowed))
        return "device-one"

    monkeypatch.setattr(tailscale, "authorize_peer", authorize)
    connection = FakeConnection(("100.64.1.3", 1234))
    result = asyncio.run(
        authentication.authenticate_handshake(DeviceAuthorization(frozenset({"device-one"})))(
            connection, None
        )
    )
    assert result is None
    assert connection.device_id == "device-one"
    assert calls == [("100.64.1.3", 1234, frozenset({"device-one"}))]


def test_unauthorized_or_direct_peers_are_denied_without_private_details(monkeypatch) -> None:
    def reject(*args):
        raise tailscale.TailscaleError("private")

    monkeypatch.setattr(tailscale, "authorize_peer", reject)
    callback = authentication.authenticate_handshake(DeviceAuthorization(frozenset({"device-one"})))
    for address in (("100.64.1.4", 1234), ("192.168.1.3", 1234), None):
        connection = FakeConnection(address)
        result = asyncio.run(callback(connection, None))
        assert result.status == HTTPStatus.FORBIDDEN
        assert result.body == "Forbidden\n"
        assert connection.device_id is None


def test_empty_authorization_list_denies_connections() -> None:
    callback = authentication.authenticate_handshake(DeviceAuthorization(frozenset()))
    connection = FakeConnection(("100.64.1.3", 1234))
    result = asyncio.run(callback(connection, None))
    assert result.status == HTTPStatus.FORBIDDEN


def test_revocation_during_identity_lookup_denies_handshake(monkeypatch) -> None:
    async def run() -> None:
        started = threading.Event()
        release = threading.Event()

        def verify(address, port, allowed):
            started.set()
            assert release.wait(5)
            return "device-one"

        monkeypatch.setattr(tailscale, "authorize_peer", verify)
        registry = DeviceAuthorization(frozenset({"device-one"}))
        callback = authentication.authenticate_handshake(registry)
        connection = FakeConnection(("100.64.1.3", 1234))
        request = asyncio.create_task(callback(connection, None))
        assert await asyncio.to_thread(started.wait, 5)
        await registry.replace(frozenset())
        release.set()
        assert (await request).status == HTTPStatus.FORBIDDEN
        assert connection.device_id is None

    asyncio.run(run())


def test_real_websocket_handshake_with_simulated_device_identity(monkeypatch) -> None:
    async def run() -> None:
        admitted = []
        authorize = True

        def verify(address, port, allowed):
            if not authorize:
                raise tailscale.TailscaleError("rejected")
            return "device-one"

        async def handler(connection):
            admitted.append(connection.device_id)
            await connection.send("ok")

        monkeypatch.setattr(tailscale, "authorize_peer", verify)
        async with serve(
            handler,
            "127.0.0.1",
            0,
            create_connection=authentication.AuthenticatedConnection,
            process_request=authentication.authenticate_handshake(
                DeviceAuthorization(frozenset({"device-one"}))
            ),
        ) as server:
            port = server.sockets[0].getsockname()[1]
            async with connect(f"ws://127.0.0.1:{port}", proxy=None) as client:
                assert await client.recv() == "ok"
            authorize = False
            with pytest.raises(InvalidStatus) as error:
                async with connect(f"ws://127.0.0.1:{port}", proxy=None):
                    pass
            assert error.value.response.status_code == HTTPStatus.FORBIDDEN
        assert admitted == ["device-one"]

    asyncio.run(run())
