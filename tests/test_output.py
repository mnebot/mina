import io
import json
import os
from datetime import datetime
from pathlib import Path

import pytest

from mina.output import OUTPUT_LOG_PATH_ENV, OutputDeliveryError, TeeTextOutput


class RecordingOutput:
    def __init__(self) -> None:
        self.responses: list[str] = []

    def send(self, response: str) -> None:
        self.responses.append(response)


class FailingOutput:
    def send(self, _response: str) -> None:
        raise RuntimeError("destination failed")


class FailingStdout:
    def write(self, _text: str) -> None:
        raise OSError("stdout failed")

    def flush(self) -> None:
        pass


def test_tee_output_preserves_response_and_writes_utf8_log_and_stdout(
    tmp_path: Path,
) -> None:
    destination = RecordingOutput()
    stdout = io.StringIO()
    log_path = tmp_path / "nested" / "mina.log"
    response = "He rebut: encén el llum ☕"
    output = TeeTextOutput(destination, log_path=log_path, stdout=stdout)

    output.send(response)

    record = json.loads(log_path.read_text(encoding="utf-8").splitlines()[0])
    assert destination.responses == [response]
    assert stdout.getvalue() == response + "\n"
    assert record["response"] == response
    assert datetime.fromisoformat(record["timestamp"]).tzinfo is not None


def test_tee_output_uses_default_path_and_appends_records(
    monkeypatch,
    tmp_path: Path,
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv(OUTPUT_LOG_PATH_ENV, raising=False)
    output = TeeTextOutput(RecordingOutput(), stdout=io.StringIO())

    output.send("first")
    output.send("second")

    log_path = tmp_path / "logs" / "mina.log"
    assert [json.loads(line)["response"] for line in log_path.read_text(
        encoding="utf-8"
    ).splitlines()] == ["first", "second"]


def test_tee_output_respects_environment_log_path(
    monkeypatch,
    tmp_path: Path,
) -> None:
    log_path = tmp_path / "configured" / "output.log"
    monkeypatch.setenv(OUTPUT_LOG_PATH_ENV, str(log_path))
    output = TeeTextOutput(RecordingOutput(), stdout=io.StringIO())

    output.send("response")

    assert json.loads(log_path.read_text(encoding="utf-8"))["response"] == "response"


def test_tee_output_rotates_old_log_files(tmp_path: Path) -> None:
    log_path = tmp_path / "mina.log"
    output = TeeTextOutput(
        RecordingOutput(),
        log_path=log_path,
        stdout=io.StringIO(),
        max_bytes=180,
        backup_count=2,
    )

    for index in range(6):
        output.send(f"response {index}")

    assert log_path.exists()
    assert log_path.with_name("mina.log.1").exists()
    assert log_path.with_name("mina.log.2").exists()
    all_records = [
        json.loads(line)["response"]
        for path in (log_path, log_path.with_name("mina.log.1"), log_path.with_name("mina.log.2"))
        for line in path.read_text(encoding="utf-8").splitlines()
    ]
    assert len(all_records) == 6
    assert all(record.startswith("response ") for record in all_records)


def test_tee_output_surfaces_log_write_failure(tmp_path: Path) -> None:
    blocked_parent = tmp_path / "not-a-directory"
    blocked_parent.write_text("file", encoding="utf-8")
    destination = RecordingOutput()
    output = TeeTextOutput(
        destination,
        log_path=blocked_parent / "mina.log",
        stdout=io.StringIO(),
    )

    with pytest.raises(OutputDeliveryError, match="response log"):
        output.send("response")

    assert destination.responses == []


def test_tee_output_surfaces_stdout_failure(tmp_path: Path) -> None:
    destination = RecordingOutput()
    output = TeeTextOutput(
        destination,
        log_path=tmp_path / "mina.log",
        stdout=FailingStdout(),
    )

    with pytest.raises(OutputDeliveryError, match="standard output"):
        output.send("response")

    assert destination.responses == []
    assert json.loads((tmp_path / "mina.log").read_text(encoding="utf-8"))[
        "response"
    ] == "response"


def test_tee_output_surfaces_existing_destination_failure(tmp_path: Path) -> None:
    output = TeeTextOutput(
        FailingOutput(),
        log_path=tmp_path / "mina.log",
        stdout=io.StringIO(),
    )

    with pytest.raises(RuntimeError, match="destination failed"):
        output.send("response")


@pytest.mark.skipif(os.name == "nt", reason="Unix file mode permissions")
def test_tee_output_creates_owner_only_log_file(tmp_path: Path) -> None:
    log_path = tmp_path / "mina.log"
    output = TeeTextOutput(RecordingOutput(), log_path=log_path, stdout=io.StringIO())

    output.send("response")

    assert log_path.stat().st_mode & 0o777 == 0o600


def test_empty_log_path_configuration_is_rejected(monkeypatch) -> None:
    monkeypatch.setenv(OUTPUT_LOG_PATH_ENV, " ")

    with pytest.raises(ValueError, match=OUTPUT_LOG_PATH_ENV):
        TeeTextOutput(RecordingOutput(), stdout=io.StringIO())
