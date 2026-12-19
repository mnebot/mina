import json
import os
import sys
from datetime import datetime
from pathlib import Path
from threading import Lock
from typing import Optional, TextIO

from mina.ports import TextOutputPort

DEFAULT_OUTPUT_LOG_PATH = Path("logs/mina.log")
OUTPUT_LOG_PATH_ENV = "MINA_OUTPUT_LOG_PATH"
DEFAULT_OUTPUT_LOG_MAX_BYTES = 5 * 1024 * 1024
DEFAULT_OUTPUT_LOG_BACKUP_COUNT = 3


class OutputDeliveryError(RuntimeError):
    """Raised when a required Core response destination cannot be written."""


class TeeTextOutput(TextOutputPort):
    _lock = Lock()

    def __init__(
        self,
        destination: TextOutputPort,
        *,
        log_path: Optional[Path] = None,
        stdout: Optional[TextIO] = None,
        max_bytes: int = DEFAULT_OUTPUT_LOG_MAX_BYTES,
        backup_count: int = DEFAULT_OUTPUT_LOG_BACKUP_COUNT,
    ) -> None:
        if max_bytes < 1:
            raise ValueError("max_bytes must be positive")
        if backup_count < 0:
            raise ValueError("backup_count must not be negative")

        configured_path = os.environ.get(OUTPUT_LOG_PATH_ENV)
        if log_path is None:
            if configured_path is not None and not configured_path.strip():
                raise ValueError(f"{OUTPUT_LOG_PATH_ENV} must not be empty")
            log_path = Path(configured_path) if configured_path else DEFAULT_OUTPUT_LOG_PATH

        self._destination = destination
        self._log_path = log_path
        self._stdout = stdout if stdout is not None else sys.stdout
        self._max_bytes = max_bytes
        self._backup_count = backup_count

    def send(self, response: str) -> None:
        with self._lock:
            try:
                self._append_log(response)
            except (OSError, UnicodeError) as error:
                raise OutputDeliveryError(
                    f"Unable to write response log at {self._log_path}"
                ) from error

            try:
                self._stdout.write(response + "\n")
                self._stdout.flush()
            except (OSError, UnicodeError) as error:
                raise OutputDeliveryError(
                    "Unable to write Core response to standard output"
                ) from error

            self._destination.send(response)

    def _append_log(self, response: str) -> None:
        self._log_path.parent.mkdir(parents=True, exist_ok=True)
        timestamp = datetime.now().astimezone().isoformat(timespec="milliseconds")
        record = json.dumps(
            {"timestamp": timestamp, "response": response},
            ensure_ascii=False,
        ).encode("utf-8") + b"\n"
        self._rotate_if_needed(len(record))

        flags = os.O_APPEND | os.O_CREAT | os.O_WRONLY | getattr(os, "O_BINARY", 0)
        descriptor = os.open(self._log_path, flags, 0o600)
        with os.fdopen(descriptor, "ab") as log_file:
            set_file_mode = getattr(os, "fchmod", None)
            if set_file_mode is not None:
                set_file_mode(log_file.fileno(), 0o600)
            log_file.write(record)
            log_file.flush()

    def _rotate_if_needed(self, incoming_size: int) -> None:
        if not self._log_path.exists():
            return
        if self._log_path.stat().st_size + incoming_size <= self._max_bytes:
            return
        if self._backup_count == 0:
            self._log_path.unlink()
            return

        for index in range(self._backup_count, 0, -1):
            source = (
                self._log_path
                if index == 1
                else self._log_path.with_name(f"{self._log_path.name}.{index - 1}")
            )
            target = self._log_path.with_name(f"{self._log_path.name}.{index}")
            if source.exists():
                if target.exists():
                    target.unlink()
                source.replace(target)
