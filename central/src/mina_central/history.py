"""Encrypted shared history and authenticated recovery for the central service."""

import base64
import binascii
from dataclasses import dataclass
import json
import os
from pathlib import Path
import tempfile
from typing import Protocol
from uuid import uuid4

from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt
from filelock import FileLock, Timeout


class HistoryError(RuntimeError):
    pass


class HistoryChanged(HistoryError):
    pass


class KeyProtector(Protocol):
    def protect(self, key: bytes) -> bytes: ...

    def unprotect(self, protected: bytes) -> bytes: ...


class WindowsAccountProtector:
    def protect(self, key: bytes) -> bytes:
        import pywintypes
        import win32crypt
        import win32cryptcon

        try:
            return win32crypt.CryptProtectData(
                key, "Mina history", None, None, None, win32cryptcon.CRYPTPROTECT_UI_FORBIDDEN
            )
        except pywintypes.error:
            raise HistoryError("Cannot protect history key for this Windows account") from None

    def unprotect(self, protected: bytes) -> bytes:
        import pywintypes
        import win32crypt
        import win32cryptcon

        try:
            return win32crypt.CryptUnprotectData(
                protected, None, None, None, win32cryptcon.CRYPTPROTECT_UI_FORBIDDEN
            )[1]
        except pywintypes.error:
            raise HistoryError("Cannot unlock history key for this Windows account") from None


@dataclass(frozen=True)
class Turn:
    user: str
    assistant: str


@dataclass(frozen=True)
class HistorySnapshot:
    generation: str
    turns: tuple[Turn, ...]

    def context(self, max_chars: int = 12000, max_messages: int = 38) -> list[dict[str, str]]:
        if max_chars < 0 or max_messages < 0:
            raise ValueError("Invalid history context limit")
        selected: list[Turn] = []
        size = 0
        for turn in reversed(self.turns):
            size += len(turn.user) + len(turn.assistant)
            if size > max_chars or (len(selected) + 1) * 2 > max_messages:
                break
            selected.append(turn)
        messages = []
        for turn in reversed(selected):
            messages.extend((
                {"role": "user", "content": turn.user},
                {"role": "assistant", "content": turn.assistant},
            ))
        return messages


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode("ascii")


def _unb64(data: object) -> bytes:
    if not isinstance(data, str):
        raise ValueError("Invalid encoded data")
    return base64.b64decode(data.encode("ascii"), altchars=b"-_", validate=True)


def _serialize(snapshot: HistorySnapshot) -> bytes:
    return json.dumps({
        "generation": snapshot.generation,
        "turns": [{"user": turn.user, "assistant": turn.assistant} for turn in snapshot.turns],
    }, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def _deserialize(data: bytes) -> HistorySnapshot:
    value = json.loads(data)
    if (
        not isinstance(value, dict)
        or set(value) != {"generation", "turns"}
        or not isinstance(value["generation"], str)
        or not value["generation"]
        or not isinstance(value["turns"], list)
    ):
        raise ValueError("Invalid history")
    turns = []
    for turn in value["turns"]:
        if (
            not isinstance(turn, dict)
            or set(turn) != {"user", "assistant"}
            or not isinstance(turn["user"], str)
            or not turn["user"].strip()
            or not isinstance(turn["assistant"], str)
            or not turn["assistant"].strip()
        ):
            raise ValueError("Invalid history turn")
        turns.append(Turn(turn["user"], turn["assistant"]))
    return HistorySnapshot(value["generation"], tuple(turns))


def _recovery_key(phrase: str, salt: bytes) -> bytes:
    if not isinstance(phrase, str) or not phrase.strip() or len(salt) != 16:
        raise HistoryError("A recovery phrase is required")
    try:
        encoded = phrase.encode("utf-8")
    except UnicodeError:
        raise HistoryError("Invalid recovery phrase") from None
    derived = Scrypt(salt=salt, length=32, n=2**15, r=8, p=1).derive(encoded)
    return base64.urlsafe_b64encode(derived)


class EncryptedHistory:
    def __init__(self, path: Path, protector: KeyProtector | None = None) -> None:
        self._path = path
        self._protector = protector if protector is not None else WindowsAccountProtector()
        self._lock = FileLock(str(path) + ".lock", timeout=10)

    def _write(self, key: bytes, snapshot: HistorySnapshot) -> None:
        envelope = json.dumps({
            "version": 1,
            "protected_key": _b64(self._protector.protect(key)),
            "ciphertext": Fernet(key).encrypt(_serialize(snapshot)).decode("ascii"),
        }, separators=(",", ":")).encode("utf-8")
        temporary: str | None = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="wb", prefix=f".{self._path.name}.", suffix=".tmp",
                dir=self._path.parent, delete=False,
            ) as file:
                temporary = file.name
                file.write(envelope)
                file.flush()
                os.fsync(file.fileno())
            os.replace(temporary, self._path)
        finally:
            if temporary is not None and os.path.exists(temporary):
                os.unlink(temporary)

    def _read(self) -> tuple[bytes, HistorySnapshot]:
        if not self._path.exists():
            key = Fernet.generate_key()
            snapshot = HistorySnapshot(str(uuid4()), ())
            self._write(key, snapshot)
            return key, snapshot
        try:
            envelope = json.loads(self._path.read_bytes())
            if (
                not isinstance(envelope, dict)
                or set(envelope) != {"version", "protected_key", "ciphertext"}
                or envelope["version"] != 1
                or isinstance(envelope["version"], bool)
                or not isinstance(envelope["ciphertext"], str)
            ):
                raise ValueError("Invalid history envelope")
            key = self._protector.unprotect(_unb64(envelope["protected_key"]))
            snapshot = _deserialize(Fernet(key).decrypt(envelope["ciphertext"].encode("ascii")))
            return key, snapshot
        except (ValueError, TypeError, UnicodeError, binascii.Error, InvalidToken):
            raise HistoryError("History is invalid or could not be authenticated") from None

    def snapshot(self) -> HistorySnapshot:
        try:
            with self._lock:
                return self._read()[1]
        except (OSError, Timeout):
            raise HistoryError("Cannot access encrypted history") from None

    def append(self, generation: str, user: str, assistant: str) -> None:
        if not isinstance(user, str) or not user.strip() or not isinstance(assistant, str) or not assistant.strip():
            raise HistoryError("Cannot store an empty conversation turn")
        try:
            with self._lock:
                key, current = self._read()
                if current.generation != generation:
                    raise HistoryChanged("History changed during the interaction")
                self._write(key, HistorySnapshot(generation, current.turns + (Turn(user, assistant),)))
        except (OSError, Timeout):
            raise HistoryError("Cannot store encrypted history") from None

    def erase(self) -> None:
        try:
            with self._lock:
                self._read()
                self._write(Fernet.generate_key(), HistorySnapshot(str(uuid4()), ()))
        except (OSError, Timeout):
            raise HistoryError("Cannot erase encrypted history") from None

    def export_recovery(self, phrase: str) -> bytes:
        try:
            with self._lock:
                key, snapshot = self._read()
                salt = os.urandom(16)
                payload = json.dumps({
                    "key": key.decode("ascii"),
                    "history": Fernet(key).encrypt(_serialize(snapshot)).decode("ascii"),
                }, separators=(",", ":")).encode("utf-8")
                return json.dumps({
                    "version": 1,
                    "salt": _b64(salt),
                    "ciphertext": Fernet(_recovery_key(phrase, salt)).encrypt(payload).decode("ascii"),
                }, separators=(",", ":")).encode("utf-8")
        except (OSError, Timeout):
            raise HistoryError("Cannot export encrypted history") from None

    def restore_recovery(self, backup: bytes, phrase: str) -> None:
        try:
            envelope = json.loads(backup)
            if (
                not isinstance(envelope, dict)
                or set(envelope) != {"version", "salt", "ciphertext"}
                or envelope["version"] != 1
                or isinstance(envelope["version"], bool)
                or not isinstance(envelope["ciphertext"], str)
            ):
                raise ValueError("Invalid recovery envelope")
            payload = json.loads(Fernet(_recovery_key(phrase, _unb64(envelope["salt"]))).decrypt(
                envelope["ciphertext"].encode("ascii")
            ))
            if not isinstance(payload, dict) or set(payload) != {"key", "history"}:
                raise ValueError("Invalid recovery payload")
            key = payload["key"].encode("ascii")
            snapshot = _deserialize(Fernet(key).decrypt(payload["history"].encode("ascii")))
            restored = HistorySnapshot(str(uuid4()), snapshot.turns)
        except (ValueError, TypeError, AttributeError, UnicodeError, binascii.Error, InvalidToken):
            raise HistoryError("Recovery phrase or backup is invalid") from None
        try:
            with self._lock:
                self._write(key, restored)
        except (OSError, Timeout):
            raise HistoryError("Cannot restore encrypted history") from None
