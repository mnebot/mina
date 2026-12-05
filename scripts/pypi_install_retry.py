import argparse
import re
import subprocess
import sys
import time
from typing import Callable, Optional

_CANDIDATE_VERSION = re.compile(r"^[0-9]+\.[0-9]+\.[0-9]+\.dev[0-9]+$")
RETRY_INTERVAL_SECONDS = 15
RETRY_WINDOW_SECONDS = 120


def install_candidate(
    version: str,
    *,
    run_command: Callable[..., object] = subprocess.run,
    sleep: Callable[[float], None] = time.sleep,
    monotonic: Callable[[], float] = time.monotonic,
) -> None:
    if _CANDIDATE_VERSION.fullmatch(version) is None:
        raise ValueError("version must be a candidate prerelease")

    command = [
        sys.executable,
        "-m",
        "pip",
        "install",
        "--disable-pip-version-check",
        "--no-cache-dir",
        "--pre",
        "--index-url",
        "https://pypi.org/simple",
        f"mina-voice-assistant=={version}",
    ]
    retry_deadline: Optional[float] = None
    while True:
        try:
            run_command(command, check=True)
            return
        except subprocess.CalledProcessError:
            now = monotonic()
            if retry_deadline is None:
                retry_deadline = now + RETRY_WINDOW_SECONDS
            remaining = retry_deadline - now
            if remaining <= 0:
                print(
                    f"Could not install candidate {version} after retrying "
                    f"for {RETRY_WINDOW_SECONDS} seconds.",
                    file=sys.stderr,
                    flush=True,
                )
                raise

            delay = min(RETRY_INTERVAL_SECONDS, remaining)
            print(
                f"Candidate install failed; retrying in {delay:g} seconds "
                f"(up to {RETRY_WINDOW_SECONDS} seconds).",
                flush=True,
            )
            sleep(delay)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("version")
    arguments = parser.parse_args()

    try:
        install_candidate(arguments.version)
    except subprocess.CalledProcessError as error:
        return error.returncode or 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
