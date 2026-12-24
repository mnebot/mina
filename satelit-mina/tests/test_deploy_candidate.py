import subprocess

import pytest

from scripts.deploy_candidate import (
    _failure_detail,
    _run,
    deploy_inventory,
    deploy_target,
    main,
)
from scripts.deployment_targets import DeploymentTarget


def test_target_deployment_uses_tailscale_ssh_and_fixed_helper(monkeypatch) -> None:
    commands = []
    monkeypatch.setattr(
        "scripts.deploy_candidate._run",
        lambda target, version: commands.append((target, version)),
    )
    target = DeploymentTarget("kitchen-pi", "mina-kitchen.tailnet.ts.net", "mina-deploy")

    deploy_target(target, "0.2.0.dev17")

    assert commands == [(target, "0.2.0.dev17")]


def test_deployment_continues_after_device_failure_and_redacts_hosts(
    monkeypatch, tmp_path, capsys
) -> None:
    targets = [
        DeploymentTarget("kitchen-pi", "private-kitchen.tailnet.ts.net", "mina-deploy"),
        DeploymentTarget("garage-pi", "private-garage.tailnet.ts.net", "mina-deploy"),
    ]
    attempted = []

    def deploy(target, _version):
        assert _version == "0.2.0.dev17"
        attempted.append(target.alias)
        if target.alias == "garage-pi":
            raise subprocess.CalledProcessError(
                1,
                [
                    "tailscale",
                    "ssh",
                    "private-garage.tailnet.ts.net",
                    "TOP_SECRET",
                ],
                stderr=(
                    "ssh: connect to host private-garage.tailnet.ts.net "
                    "port 22: No route to host"
                ),
            )

    monkeypatch.setattr("scripts.deploy_candidate.deploy_target", deploy)
    diagnostics = tmp_path / "diagnostics.txt"

    assert (
        deploy_inventory(targets, "0.2.0.dev17", diagnostics)
        is False
    )
    assert attempted == ["kitchen-pi", "garage-pi"]
    content = diagnostics.read_text(encoding="utf-8")
    assert "kitchen-pi: passed candidate 0.2.0.dev17" in content
    assert "garage-pi: failed" in content
    assert "private-kitchen" not in content
    assert "private-garage" not in content
    assert "TOP_SECRET" not in content
    assert "encén el llum" not in content
    assert "/var/log/mina/deploy.log" in content
    output = capsys.readouterr().out
    assert "No route to host" in output
    assert "private-garage" not in output
    assert "TOP_SECRET" not in output


def test_all_devices_must_pass_for_deployment_success(monkeypatch, tmp_path) -> None:
    targets = [
        DeploymentTarget("kitchen-pi", "private-kitchen.tailnet.ts.net", "mina-deploy"),
        DeploymentTarget("garage-pi", "private-garage.tailnet.ts.net", "mina-deploy"),
    ]
    attempted = []

    def deploy(target, version):
        attempted.append((target.alias, version))

    monkeypatch.setattr(
        "scripts.deploy_candidate.deploy_target",
        deploy,
    )
    diagnostics = tmp_path / "diagnostics.txt"

    assert deploy_inventory(targets, "0.2.0.dev17", diagnostics) is True
    assert attempted == [
        ("kitchen-pi", "0.2.0.dev17"),
        ("garage-pi", "0.2.0.dev17"),
    ]
    content = diagnostics.read_text(encoding="utf-8")
    assert "kitchen-pi: passed candidate 0.2.0.dev17" in content
    assert "garage-pi: passed candidate 0.2.0.dev17" in content
    assert "private-" not in content


def test_deployment_rejects_stable_version_before_connecting(monkeypatch) -> None:
    def fail_if_called(_command):
        assert _command[0] == "tailscale"
        pytest.fail("No Tailscale command should run for an invalid candidate")

    monkeypatch.setattr("scripts.deploy_candidate._run", fail_if_called)

    with pytest.raises(ValueError, match="candidate prerelease"):
        deploy_target(
            DeploymentTarget("kitchen-pi", "pi.tailnet.ts.net", "mina-deploy"),
            "0.2.0",
        )


def test_run_uses_checked_textual_subprocess(monkeypatch) -> None:
    calls = []
    monkeypatch.setattr(
        "scripts.deploy_candidate.subprocess.run",
        lambda *args, **kwargs: calls.append((args, kwargs)),
    )

    target = DeploymentTarget("kitchen-pi", "pi.ts.net", "mina-deploy")
    _run(target, "0.2.0.dev1")

    assert calls == [
        (
            (
                [
                    "tailscale",
                    "ssh",
                    "mina-deploy@pi.ts.net",
                    "sudo",
                    "-n",
                    "/usr/local/sbin/mina-deploy-candidate",
                    "0.2.0.dev1",
                ],
            ),
            {
                "stdout": subprocess.PIPE,
                "stderr": subprocess.PIPE,
                "check": True,
                "text": True,
            },
        )
    ]


def test_failure_detail_redacts_host_and_destination() -> None:
    target = DeploymentTarget("kitchen-pi", "pi.private.ts.net", "mina-deploy")
    error = subprocess.CalledProcessError(
        1,
        ["tailscale"],
        output="failed for mina-deploy@pi.private.ts.net",
        stderr="host pi.private.ts.net is unreachable",
    )

    detail = _failure_detail(target, error)

    assert "kitchen-pi" in detail
    assert "pi.private.ts.net" not in detail
    assert "mina-deploy@" not in detail


def test_failure_detail_falls_back_to_status_or_os_error() -> None:
    target = DeploymentTarget("kitchen-pi", "pi.ts.net", "mina-deploy")
    no_output = subprocess.CalledProcessError(7, ["tailscale"])
    os_error = OSError("message")
    os_error.strerror = "permission denied"

    assert _failure_detail(target, no_output) == "remote command exited with status 7"
    assert _failure_detail(target, os_error) == (
        "could not start deployment command: permission denied"
    )
    assert _failure_detail(target, RuntimeError("other")) == "other"


def test_deployment_records_os_error_and_returns_failure(monkeypatch, tmp_path) -> None:
    target = DeploymentTarget("kitchen-pi", "pi.ts.net", "mina-deploy")

    def deployment_fails(*_args):
        raise FileNotFoundError("missing")

    monkeypatch.setattr("scripts.deploy_candidate.deploy_target", deployment_fails)
    diagnostics = tmp_path / "diagnostics.txt"

    assert deploy_inventory([target], "0.2.0.dev1", diagnostics) is False
    assert diagnostics.read_text(encoding="utf-8").startswith("kitchen-pi: failed")


def test_deploy_candidate_cli_reports_invalid_inventory(monkeypatch, tmp_path) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        "sys.argv",
        [
            "deploy_candidate",
            "--version",
            "0.2.0.dev1",
        ],
    )

    with pytest.raises(SystemExit) as raised:
        main()
    assert raised.value.code == 2
