import subprocess

import pytest

from scripts.pypi_install_retry import install_candidate


def test_install_candidate_retries_and_succeeds_when_pypi_is_delayed() -> None:
    attempts = 0
    clock = 0.0
    sleeps: list[float] = []

    def run_command(command: list[str], *, check: bool) -> None:
        nonlocal attempts
        attempts += 1
        assert check is True
        assert "mina-voice-assistant==0.1.1.dev42" in command
        if attempts < 3:
            raise subprocess.CalledProcessError(1, command)

    def sleep(seconds: float) -> None:
        nonlocal clock
        sleeps.append(seconds)
        clock += seconds

    install_candidate(
        "0.1.1.dev42",
        run_command=run_command,
        sleep=sleep,
        monotonic=lambda: clock,
    )

    assert attempts == 3
    assert sleeps == [15, 15]


def test_install_candidate_stops_after_two_minutes_of_retries() -> None:
    attempts = 0
    clock = 0.0
    sleeps: list[float] = []

    def run_command(command: list[str], *, check: bool) -> None:
        nonlocal attempts
        attempts += 1
        raise subprocess.CalledProcessError(1, command)

    def sleep(seconds: float) -> None:
        nonlocal clock
        sleeps.append(seconds)
        clock += seconds

    with pytest.raises(subprocess.CalledProcessError):
        install_candidate(
            "0.1.1.dev42",
            run_command=run_command,
            sleep=sleep,
            monotonic=lambda: clock,
        )

    assert attempts == 9
    assert sleeps == [15] * 8
    assert sum(sleeps) == 120


def test_install_candidate_rejects_non_candidate_versions() -> None:
    def run_command(command: list[str], *, check: bool) -> None:
        raise AssertionError("pip must not run for an invalid version")

    with pytest.raises(ValueError, match="candidate prerelease"):
        install_candidate("0.1.1", run_command=run_command)
