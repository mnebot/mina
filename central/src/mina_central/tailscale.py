"""Fail-closed local Tailscale address and device-identity checks."""

import ipaddress
import json
import shutil
import subprocess
from typing import Any


_NETWORKS = (
    ipaddress.ip_network("100.64.0.0/10"),
    ipaddress.ip_network("fd7a:115c:a1e0::/48"),
)


class TailscaleError(RuntimeError):
    pass


def _address(value: str) -> ipaddress.IPv4Address | ipaddress.IPv6Address:
    try:
        address = ipaddress.ip_address(value)
    except ValueError as error:
        raise TailscaleError("Invalid Tailscale address") from error
    if getattr(address, "scope_id", None) is not None or not any(
        address in network for network in _NETWORKS
    ):
        raise TailscaleError("Address is not a Tailscale device address")
    return address


def _query(*arguments: str) -> dict[str, Any]:
    executable = shutil.which("tailscale")
    if executable is None:
        raise TailscaleError("Tailscale is unavailable")
    try:
        result = subprocess.run(
            [executable, *arguments],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        if result.returncode != 0:
            raise TailscaleError("Tailscale lookup failed")
        payload = json.loads(result.stdout)
    except (OSError, subprocess.TimeoutExpired, ValueError) as error:
        raise TailscaleError("Tailscale lookup failed") from error
    if not isinstance(payload, dict):
        raise TailscaleError("Tailscale returned invalid data")
    return payload


def backend_running() -> bool:
    return _query("status", "--json").get("BackendState") == "Running"


def local_ipv4_address() -> str:
    status = _query("status", "--json")
    own = status.get("Self")
    if (
        status.get("BackendState") != "Running"
        or not isinstance(own, dict)
        or not isinstance(own.get("TailscaleIPs"), list)
    ):
        raise TailscaleError("No active local Tailscale address is available")
    addresses = own["TailscaleIPs"]
    if any(not isinstance(value, str) for value in addresses):
        raise TailscaleError("Tailscale returned invalid local addresses")
    ipv4_addresses = [address for address in map(_address, addresses) if address.version == 4]
    if len(ipv4_addresses) != 1:
        raise TailscaleError("Expected exactly one local Tailscale IPv4 address")
    return str(ipv4_addresses[0])


def local_address(configured_address: str) -> str:
    requested = _address(configured_address)
    status = _query("status", "--json")
    own = status.get("Self")
    if (
        status.get("BackendState") != "Running"
        or not isinstance(own, dict)
        or not isinstance(own.get("TailscaleIPs"), list)
        or str(requested) not in own["TailscaleIPs"]
    ):
        raise TailscaleError("Configured address is not an active local Tailscale address")
    return str(requested)


def authorize_peer(peer_address: str, peer_port: int, allowed_devices: frozenset[str]) -> str:
    peer = _address(peer_address)
    if (
        isinstance(peer_port, bool)
        or not 1 <= peer_port <= 65535
        or not allowed_devices
        or any(not item or item != item.strip() for item in allowed_devices)
    ):
        raise TailscaleError("Invalid peer or empty device authorization list")
    endpoint = f"[{peer}]:{peer_port}" if peer.version == 6 else f"{peer}:{peer_port}"
    result = _query("whois", "--json", "--proto", "tcp", endpoint)
    node = result.get("Node")
    if not isinstance(node, dict):
        raise TailscaleError("Tailscale did not identify the peer")
    stable_id = node.get("StableID")
    addresses = node.get("Addresses")
    if not isinstance(stable_id, str) or not stable_id or stable_id not in allowed_devices:
        raise TailscaleError("Tailscale device is not authorized")
    if not isinstance(addresses, list):
        raise TailscaleError("Tailscale did not return the peer's addresses")
    matched = False
    for candidate in addresses:
        if not isinstance(candidate, str):
            raise TailscaleError("Tailscale returned invalid peer addresses")
        try:
            network = ipaddress.ip_interface(candidate)
        except ValueError as error:
            raise TailscaleError("Tailscale returned invalid peer addresses") from error
        if network.ip == peer and network.network.prefixlen == network.max_prefixlen:
            matched = True
    if not matched:
        raise TailscaleError("Tailscale peer identity does not match the connection")
    return stable_id
