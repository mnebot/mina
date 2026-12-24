import io
import json
import logging
import socket
import sys
import threading
from pathlib import Path

import pytest

from mina import cli
from mina.protocol import MAX_MESSAGE_BYTES, decode_response, encode_request, process_request
from mina.service import _remove_stale_socket, main as service_main, serve


@pytest.fixture(autouse=True)
def isolate_response_log(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setenv("MINA_OUTPUT_LOG_PATH", str(tmp_path / "mina.log"))


def test_service_processes_text_through_core() -> None:
    response = process_request(encode_request("encén el llum"))

    assert decode_response(response) == "He rebut: encén el llum"


def test_service_fans_core_response_out_to_stdout_and_log(tmp_path: Path) -> None:
    stdout = io.StringIO()
    log_path = tmp_path / "output" / "mina.log"

    response = process_request(
        encode_request("encén el llum"),
        output_log_path=log_path,
        stdout=stdout,
    )

    assert decode_response(response) == "He rebut: encén el llum"
    assert stdout.getvalue() == "He rebut: encén el llum\n"
    assert json.loads(log_path.read_text(encoding="utf-8"))["response"] == (
        "He rebut: encén el llum"
    )


def test_service_returns_delivery_error_when_log_cannot_be_written(
    tmp_path: Path,
) -> None:
    blocked_parent = tmp_path / "not-a-directory"
    blocked_parent.write_text("file", encoding="utf-8")

    response = process_request(
        encode_request("request"),
        output_log_path=blocked_parent / "mina.log",
        stdout=io.StringIO(),
    )

    assert json.loads(response) == {"error": "Response delivery failed"}


def test_service_rejects_malformed_requests_without_echoing_them() -> None:
    response = process_request(b'{"text":"private text"')

    assert json.loads(response) == {"error": "Invalid request"}
    assert b"private text" not in response


@pytest.mark.parametrize(
    "message",
    [
        b"x" * (MAX_MESSAGE_BYTES + 1),
        b'{"text":"missing newline"}',
        b"\xff\n",
        b"{invalid\n",
        b"[]\n",
        b'{"text":1}\n',
    ],
)
def test_service_rejects_invalid_request_shapes(message: bytes) -> None:
    assert json.loads(process_request(message)) == {"error": "Invalid request"}


def test_encode_request_rejects_oversized_text() -> None:
    with pytest.raises(ValueError, match="too large"):
        encode_request("x" * MAX_MESSAGE_BYTES)


@pytest.mark.parametrize(
    "message",
    [
        b"\xff",
        b"{invalid",
        b"[]",
        b'{"error":"unavailable"}',
        b'{"response":1}',
    ],
)
def test_decode_response_rejects_invalid_responses(message: bytes) -> None:
    with pytest.raises(RuntimeError):
        decode_response(message)


def test_operational_logs_do_not_include_request_or_response_text(caplog) -> None:
    request_text = "private request"
    caplog.set_level(logging.INFO, logger="mina.protocol")

    process_request(encode_request(request_text))

    assert "Processed text request" in caplog.text
    assert request_text not in caplog.text
    assert f"He rebut: {request_text}" not in caplog.text


def test_cli_reports_unavailable_service(monkeypatch, capsys) -> None:
    class UnavailableSocket:
        def __init__(self, *_args) -> None:
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_args) -> None:
            pass

        def connect(self, _address: str) -> None:
            raise FileNotFoundError("socket is unavailable")

    monkeypatch.setattr(socket, "AF_UNIX", 1, raising=False)
    monkeypatch.setattr(socket, "socket", UnavailableSocket)
    monkeypatch.setattr(sys, "argv", ["mina", "hello"])

    assert cli.main() == 1
    captured = capsys.readouterr()
    assert "socket is unavailable" in captured.err
    assert captured.out == ""


def test_cli_sends_and_prints_response(monkeypatch, capsys) -> None:
    monkeypatch.setattr(cli, "send_text", lambda *_args: "response")
    monkeypatch.setattr(sys, "argv", ["mina", "hello"])

    assert cli.main() == 0
    assert capsys.readouterr().out == "response\n"


def test_cli_reports_invalid_service_response(monkeypatch, capsys) -> None:
    def invalid_response(*_args):
        raise ValueError("invalid response")

    monkeypatch.setattr(cli, "send_text", invalid_response)
    monkeypatch.setattr(sys, "argv", ["mina", "hello"])

    assert cli.main() == 1
    assert "invalid response" in capsys.readouterr().err


def test_send_text_rejects_platforms_without_unix_sockets(monkeypatch) -> None:
    monkeypatch.delattr(socket, "AF_UNIX", raising=False)

    with pytest.raises(RuntimeError, match="not supported"):
        cli.send_text("hello")


def test_send_text_rejects_closed_connection(monkeypatch, tmp_path) -> None:
    class ClosedSocket:
        def __init__(self, *_args) -> None:
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_args) -> None:
            pass

        def connect(self, _address: str) -> None:
            pass

        def sendall(self, _message: bytes) -> None:
            pass

        def makefile(self, _mode: str):
            from io import BytesIO

            return BytesIO(b"")

    monkeypatch.setattr(socket, "AF_UNIX", 1, raising=False)
    monkeypatch.setattr(socket, "socket", ClosedSocket)

    with pytest.raises(RuntimeError, match="closed the connection"):
        cli.send_text("hello", tmp_path / "mina.sock")


def test_remove_stale_socket_rejects_non_socket_path(tmp_path) -> None:
    socket_path = tmp_path / "not-a-socket"
    socket_path.write_text("data", encoding="utf-8")

    with pytest.raises(RuntimeError, match="not a socket"):
        _remove_stale_socket(socket_path)


def test_remove_stale_socket_unlinks_refused_socket(monkeypatch, tmp_path) -> None:
    socket_path = tmp_path / "stale.sock"
    socket_path.write_text("", encoding="utf-8")

    class Probe:
        def connect(self, _address: str) -> None:
            raise ConnectionRefusedError

        def close(self) -> None:
            pass

    monkeypatch.setattr("mina.service.stat.S_ISSOCK", lambda _mode: True)
    monkeypatch.setattr(socket, "AF_UNIX", 1, raising=False)
    monkeypatch.setattr(socket, "socket", lambda *_args: Probe())

    _remove_stale_socket(socket_path)

    assert not socket_path.exists()


def test_remove_stale_socket_rejects_active_socket(monkeypatch, tmp_path) -> None:
    socket_path = tmp_path / "active.sock"
    socket_path.write_text("", encoding="utf-8")

    class Probe:
        closed = False

        def connect(self, _address: str) -> None:
            pass

        def close(self) -> None:
            self.closed = True

    probe = Probe()
    monkeypatch.setattr("mina.service.stat.S_ISSOCK", lambda _mode: True)
    monkeypatch.setattr(socket, "AF_UNIX", 1, raising=False)
    monkeypatch.setattr(socket, "socket", lambda *_args: probe)

    with pytest.raises(RuntimeError, match="already listening"):
        _remove_stale_socket(socket_path)
    assert probe.closed


def test_service_main_runs_with_default_socket(monkeypatch) -> None:
    monkeypatch.setattr(sys, "argv", ["mina-service"])
    monkeypatch.setattr("mina.service.signal.signal", lambda *_args: None)
    calls = []
    monkeypatch.setattr("mina.service.serve", lambda *args, **kwargs: calls.append((args, kwargs)))

    assert service_main() == 0
    assert len(calls) == 1
    assert calls[0][0] == (Path("/run/mina/mina.sock"),)
    assert isinstance(calls[0][1]["stop_event"], threading.Event)


def test_service_main_accepts_configured_socket_path(monkeypatch, tmp_path) -> None:
    socket_path = tmp_path / "mina.sock"
    monkeypatch.setattr(
        sys,
        "argv",
        ["mina-service", "--socket-path", str(socket_path)],
    )
    monkeypatch.setattr("mina.service.signal.signal", lambda *_args: None)
    calls = []
    monkeypatch.setattr(
        "mina.service.serve",
        lambda *args, **kwargs: calls.append((args, kwargs)),
    )

    assert service_main() == 0
    assert calls[0][0] == (socket_path,)
    assert isinstance(calls[0][1]["stop_event"], threading.Event)


@pytest.mark.parametrize("error", [OSError("socket error"), RuntimeError("runtime error")])
def test_service_main_reports_startup_errors(monkeypatch, error) -> None:
    monkeypatch.setattr(sys, "argv", ["mina-service"])
    monkeypatch.setattr("mina.service.signal.signal", lambda *_args: None)

    def fail_to_start(*_args, **_kwargs):
        raise error

    monkeypatch.setattr("mina.service.serve", fail_to_start)

    with pytest.raises(SystemExit) as raised:
        service_main()
    assert raised.value.code == 1


def test_serve_stops_after_accepting_request(monkeypatch, tmp_path) -> None:
    socket_path = tmp_path / "mina.sock"
    stop_event = threading.Event()
    ready_event = threading.Event()
    received = []

    class Connection:
        def __enter__(self):
            return self

        def __exit__(self, *_args) -> None:
            pass

        def makefile(self, _mode: str):
            from io import BytesIO

            return BytesIO(encode_request("hello"))

        def sendall(self, response: bytes) -> None:
            received.append(response)

    class Listener:
        def bind(self, address: str) -> None:
            Path(address).touch()

        def listen(self) -> None:
            pass

        def settimeout(self, _timeout: float) -> None:
            pass

        def accept(self):
            stop_event.set()
            return Connection(), None

        def close(self) -> None:
            pass

    monkeypatch.setattr(socket, "AF_UNIX", 1, raising=False)
    monkeypatch.setattr(socket, "socket", lambda *_args: Listener())

    serve(socket_path, stop_event=stop_event, ready_event=ready_event)

    assert ready_event.is_set()
    assert decode_response(received[0]) == "He rebut: hello"
    assert not socket_path.exists()


def test_serve_handles_timeout_and_cleans_up(monkeypatch, tmp_path) -> None:
    socket_path = tmp_path / "mina.sock"
    stop_event = threading.Event()

    class Listener:
        closed = False

        def bind(self, address: str) -> None:
            Path(address).touch()

        def listen(self) -> None:
            pass

        def settimeout(self, _timeout: float) -> None:
            pass

        def accept(self):
            stop_event.set()
            raise socket.timeout

        def close(self) -> None:
            self.closed = True

    listener = Listener()
    monkeypatch.setattr(socket, "AF_UNIX", 1, raising=False)
    monkeypatch.setattr(socket, "socket", lambda *_args: listener)

    serve(socket_path, stop_event=stop_event)

    assert listener.closed
    assert not socket_path.exists()


def test_serve_rejects_platform_without_unix_sockets(monkeypatch, tmp_path) -> None:
    monkeypatch.delattr(socket, "AF_UNIX", raising=False)

    with pytest.raises(RuntimeError, match="not supported"):
        serve(tmp_path / "mina.sock")


@pytest.mark.skipif(not hasattr(socket, "AF_UNIX"), reason="Unix sockets unavailable")
def test_cli_round_trip_to_resident_service(tmp_path: Path) -> None:
    socket_path = tmp_path / "mina.sock"
    ready_event = threading.Event()
    stop_event = threading.Event()
    server = threading.Thread(
        target=serve,
        args=(socket_path,),
        kwargs={"stop_event": stop_event, "ready_event": ready_event},
        daemon=True,
    )
    server.start()
    try:
        assert ready_event.wait(timeout=2)
        assert cli.send_text("encén el llum", socket_path) == "He rebut: encén el llum"
    finally:
        stop_event.set()
        server.join(timeout=2)
    assert not server.is_alive()
