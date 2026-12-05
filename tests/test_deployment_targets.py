import json

import pytest

from scripts.deployment_targets import (
    DeploymentTarget,
    _valid_host,
    main,
    parse_inventory,
    write_inventory,
)


def test_empty_inventory_is_rejected() -> None:
    with pytest.raises(ValueError, match="empty"):
        parse_inventory(" ")

    with pytest.raises(ValueError, match="at least one"):
        parse_inventory('{"devices":[]}')


def test_malformed_or_unsafe_inventory_is_rejected() -> None:
    with pytest.raises(ValueError, match="valid JSON"):
        parse_inventory("{invalid")

    with pytest.raises(ValueError, match="safe identifier"):
        parse_inventory(
            '{"devices":[{"alias":"pi;touch","host":"pi-a.tailnet.ts.net",'
            '"user":"mina-deploy"}]}'
        )


def test_valid_inventory_parses_and_writes_private_json(tmp_path) -> None:
    raw = json.dumps(
        {
            "devices": [
                {
                    "alias": "kitchen-pi",
                    "host": "mina-kitchen.tailnet.example.ts.net",
                    "user": "mina-deploy",
                },
                {"alias": "garage-pi", "host": "100.64.0.12", "user": "mina-deploy"},
            ]
        }
    )

    targets = parse_inventory(raw)
    output = tmp_path / "private" / "targets.json"
    write_inventory(output, targets)

    assert targets == [
        DeploymentTarget("kitchen-pi", "mina-kitchen.tailnet.example.ts.net", "mina-deploy"),
        DeploymentTarget("garage-pi", "100.64.0.12", "mina-deploy"),
    ]
    assert json.loads(output.read_text(encoding="utf-8"))["devices"][0]["alias"] == "kitchen-pi"


def test_duplicate_aliases_and_non_deploy_users_are_rejected() -> None:
    with pytest.raises(ValueError, match="unique"):
        parse_inventory(
            '{"devices":['
            '{"alias":"pi-a","host":"pi-a.tailnet.ts.net","user":"mina-deploy"},'
            '{"alias":"pi-a","host":"pi-b.tailnet.ts.net","user":"mina-deploy"}'
            ']}'
        )

    with pytest.raises(ValueError, match="mina-deploy"):
        parse_inventory(
            '{"devices":[{"alias":"pi-a","host":"pi-a.tailnet.ts.net","user":"mina"}]}'
        )


@pytest.mark.parametrize(
    "inventory",
    [
        "[]",
        '{"extra":[]}',
        '{"devices":{}}',
        '{"devices":[{"alias":"pi-a","host":"bad host","user":"mina-deploy"}]}',
        '{"devices":[{"alias":"pi-a","host":4,"user":"mina-deploy"}]}',
        '{"devices":[{"alias":"pi-a","host":"pi-a.ts.net","user":4}]}',
    ],
)
def test_inventory_rejects_invalid_shapes_and_fields(inventory: str) -> None:
    with pytest.raises(ValueError):
        parse_inventory(inventory)


def test_ipv6_destination_is_bracketed_and_host_validation_is_strict() -> None:
    target = DeploymentTarget("pi-a", "2001:db8::1", "mina-deploy")

    assert target.ssh_destination == "mina-deploy@[2001:db8::1]"
    assert _valid_host("pi-a.example.ts.net")
    assert _valid_host("2001:db8::1")
    assert not _valid_host("")
    assert not _valid_host(None)
    assert not _valid_host("bad host")


def test_inventory_cli_requires_environment_variable(monkeypatch) -> None:
    monkeypatch.setattr("sys.argv", ["deployment_targets", "--output", "targets.json"])
    monkeypatch.delenv("MINA_TARGETS_JSON", raising=False)

    with pytest.raises(SystemExit) as raised:
        main()
    assert raised.value.code == 2


def test_inventory_cli_writes_targets(monkeypatch, tmp_path, capsys) -> None:
    output = tmp_path / "targets.json"
    monkeypatch.setattr("sys.argv", ["deployment_targets", "--output", str(output)])
    monkeypatch.setenv(
        "MINA_TARGETS_JSON",
        '{"devices":[{"alias":"pi-a","host":"pi-a.ts.net","user":"mina-deploy"}]}',
    )

    assert main() == 0
    assert json.loads(output.read_text(encoding="utf-8"))["devices"][0]["alias"] == "pi-a"
    assert "Validated 1 deployment targets: pi-a" in capsys.readouterr().out
