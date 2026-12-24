import argparse
from pathlib import Path
import re
import subprocess

from scripts.deployment_targets import DeploymentTarget, parse_inventory

_CANDIDATE_VERSION = re.compile(
    r"^(?P<major>\d{1,9})\.(?P<minor>\d{1,9})\."
    r"(?P<micro>\d{1,9})\.dev(?P<development>\d{1,9})$"
)
_INVENTORY_FILE = Path("mina-targets.json")
_DIAGNOSTICS_FILE = Path("mina-deployment-diagnostics.txt")


def _run(target: DeploymentTarget, version: str) -> None:
    subprocess.run(
        [
            "tailscale",
            "ssh",
            target.ssh_destination,
            "sudo",
            "-n",
            "/usr/local/sbin/mina-deploy-candidate",
            version,
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=True,
        text=True,
    )


def _failure_detail(target: DeploymentTarget, error: Exception) -> str:
    if isinstance(error, subprocess.CalledProcessError):
        output = "\n".join(
            text.strip()
            for text in (error.stdout, error.stderr)
            if isinstance(text, str) and text.strip()
        )
        if not output:
            return f"remote command exited with status {error.returncode}"
    elif isinstance(error, OSError):
        return f"could not start deployment command: {error.strerror or type(error).__name__}"
    else:
        return str(error)

    return output.replace(target.ssh_destination, target.alias).replace(
        target.host, target.alias
    )


def deploy_target(target: DeploymentTarget, version: str) -> None:
    match = _CANDIDATE_VERSION.fullmatch(version)
    if match is None:
        raise ValueError("version must be a candidate prerelease")
    safe_version = (
        f"{int(match.group('major'))}.{int(match.group('minor'))}."
        f"{int(match.group('micro'))}.dev{int(match.group('development'))}"
    )
    _run(target, safe_version)


def deploy_inventory(
    targets: list[DeploymentTarget],
    version: str,
    diagnostics_file: Path,
) -> bool:
    results = []
    for target in targets:
        try:
            deploy_target(target, version)
        except (OSError, subprocess.CalledProcessError, ValueError) as error:
            results.append(
                f"{target.alias}: failed; inspect /var/log/mina/deploy.log on the device"
            )
            detail = _failure_detail(target, error)
            print(
                f"[{target.alias}] deployment failed: {detail}; "
                "on-device log: /var/log/mina/deploy.log"
            )
        else:
            results.append(f"{target.alias}: passed candidate {version}")
            print(f"[{target.alias}] candidate {version} passed")

    diagnostics_file.write_text("\n".join(results) + "\n", encoding="utf-8")
    return all(": passed " in result for result in results)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--version", required=True)
    arguments = parser.parse_args()

    try:
        targets = parse_inventory(_INVENTORY_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        parser.error(str(error))

    success = deploy_inventory(
        targets,
        arguments.version,
        _DIAGNOSTICS_FILE,
    )
    return 0 if success else 1


if __name__ == "__main__":
    raise SystemExit(main())
