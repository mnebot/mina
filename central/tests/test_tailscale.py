import subprocess

import pytest

from mina_central import tailscale


ADDRESS = "100.64.1.2"
PEER = "100.64.1.3"


def status(addresses=None, state="Running"):
    return {"BackendState": state, "Self": {"TailscaleIPs": addresses or [ADDRESS]}}


def whois(identifier="device-one", addresses=None):
    return {"Node": {"StableID": identifier, "Addresses": addresses or [PEER + "/32"]}}


def test_local_listener_must_use_current_tailscale_address(monkeypatch) -> None:
    monkeypatch.setattr(tailscale, "_query", lambda *args: status())
    assert tailscale.local_address(ADDRESS) == ADDRESS
    for value in ("127.0.0.1", "0.0.0.0", "192.168.1.1", PEER):
        with pytest.raises(tailscale.TailscaleError):
            tailscale.local_address(value)
    monkeypatch.setattr(tailscale, "_query", lambda *args: status(state="Stopped"))
    with pytest.raises(tailscale.TailscaleError):
        tailscale.local_address(ADDRESS)


def test_detects_local_ipv4_when_ipv6_is_also_available(monkeypatch) -> None:
    monkeypatch.setattr(
        tailscale, "_query",
        lambda *args: status(["fd7a:115c:a1e0::1", ADDRESS]),
    )
    assert tailscale.local_ipv4_address() == ADDRESS


@pytest.mark.parametrize(
    "response",
    [
        status(state="Stopped"),
        {"BackendState": "Running", "Self": {"TailscaleIPs": []}},
        {"BackendState": "Running", "Self": {"TailscaleIPs": ["fd7a:115c:a1e0::1"]}},
        status([ADDRESS, PEER]),
        status(["192.168.1.1"]),
        status([None]),
        {"BackendState": "Running", "Self": None},
    ],
)
def test_local_ipv4_detection_rejects_unavailable_or_invalid_status(monkeypatch, response) -> None:
    monkeypatch.setattr(tailscale, "_query", lambda *args: response)
    with pytest.raises(tailscale.TailscaleError):
        tailscale.local_ipv4_address()


def test_only_individually_authorized_device_is_accepted(monkeypatch) -> None:
    queries = []

    def query(*args):
        queries.append(args)
        return whois()

    monkeypatch.setattr(tailscale, "_query", query)
    assert tailscale.authorize_peer(PEER, 1234, frozenset({"device-one"})) == "device-one"
    assert queries == [("whois", "--json", "--proto", "tcp", f"{PEER}:1234")]
    with pytest.raises(tailscale.TailscaleError):
        tailscale.authorize_peer(PEER, 1234, frozenset({"other"}))
    with pytest.raises(tailscale.TailscaleError):
        tailscale.authorize_peer(PEER, 1234, frozenset())
    with pytest.raises(tailscale.TailscaleError):
        tailscale.authorize_peer(PEER, 1234, frozenset({""}))
    with pytest.raises(tailscale.TailscaleError):
        tailscale.authorize_peer("192.168.1.3", 1234, frozenset({"device-one"}))


def test_wrong_or_subnet_peer_address_is_not_accepted(monkeypatch) -> None:
    for addresses in ([ADDRESS + "/32"], [PEER + "/24"], ["invalid"]):
        monkeypatch.setattr(tailscale, "_query", lambda *args: whois(addresses=addresses))
        with pytest.raises(tailscale.TailscaleError):
            tailscale.authorize_peer(PEER, 1234, frozenset({"device-one"}))


def test_tailscale_lookup_errors_do_not_expose_command_output(monkeypatch) -> None:
    monkeypatch.setattr(tailscale.shutil, "which", lambda _: "tailscale")
    monkeypatch.setattr(
        tailscale.subprocess,
        "run",
        lambda *args, **kwargs: subprocess.CompletedProcess(args, 1, "", "private"),
    )
    with pytest.raises(tailscale.TailscaleError, match="Tailscale lookup failed"):
        tailscale._query("status", "--json")


def test_ipv6_whois_uses_bracketed_socket_address(monkeypatch) -> None:
    queries = []
    peer = "fd7a:115c:a1e0::1"

    def query(*args):
        queries.append(args)
        return whois(addresses=[peer + "/128"])

    monkeypatch.setattr(tailscale, "_query", query)
    assert tailscale.authorize_peer(peer, 1234, frozenset({"device-one"})) == "device-one"
    assert queries == [("whois", "--json", "--proto", "tcp", f"[{peer}]:1234")]
