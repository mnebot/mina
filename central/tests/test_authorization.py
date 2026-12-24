import asyncio

import pytest

from mina_central import tailscale
from mina_central.authorization import (
    AuthorizationConfigError,
    DeviceAuthorization,
    load_allowlist,
)


@pytest.mark.parametrize("text", ['{}', '[""]', '[" a"]', '["a","a"]', '[{}]', 'broken'])
def test_invalid_allowlist_fails_closed(tmp_path, text) -> None:
    path = tmp_path / "devices.json"
    path.write_text(text, encoding="utf-8")
    with pytest.raises(AuthorizationConfigError):
        load_allowlist(path)


def test_allowlist_supports_individual_devices_and_disabling_all(tmp_path) -> None:
    path = tmp_path / "devices.json"
    path.write_text('["first","second"]', encoding="utf-8")
    assert load_allowlist(path) == frozenset({"first", "second"})
    path.write_text("[]", encoding="utf-8")
    assert load_allowlist(path) == frozenset()


def test_revoking_one_device_disconnects_its_sessions_only() -> None:
    async def run() -> None:
        class Connection:
            def __init__(self):
                self.closed = False

            async def close(self, *, code, reason):
                assert code == 1008
                self.closed = True

        first, another_first, second = Connection(), Connection(), Connection()
        registry = DeviceAuthorization(frozenset({"first", "second"}))
        assert registry.register("first", first)
        assert registry.register("first", another_first)
        assert registry.register("second", second)
        await registry.replace(frozenset({"second"}))
        assert first.closed and another_first.closed
        assert not second.closed
        assert not registry.register("first", Connection())
        registry.unregister("first", first)
        registry.unregister("first", another_first)
        registry.unregister("second", second)

    asyncio.run(run())


def test_tailscale_revocation_disconnects_only_the_affected_device(monkeypatch) -> None:
    async def run() -> None:
        class Connection:
            def __init__(self, address):
                self.remote_address = (address, 1234)
                self.closed = False

            async def close(self, *, code, reason):
                self.closed = True

        def verify(address, port, allowed):
            if address == "100.64.1.1":
                raise tailscale.TailscaleError("device removed")
            return "second"

        monkeypatch.setattr(tailscale, "authorize_peer", verify)
        first, second = Connection("100.64.1.1"), Connection("100.64.1.2")
        registry = DeviceAuthorization(frozenset({"first", "second"}))
        assert registry.register("first", first)
        assert registry.register("second", second)
        await registry.revalidate()
        assert first.closed
        assert not second.closed

    asyncio.run(run())
