"""Strict decoding of voice-protocol control messages."""

from importlib.resources import files
import json
from typing import Any
from uuid import UUID

from jsonschema import Draft202012Validator


_SCHEMA = json.loads(files("mina_central").joinpath("voice.schema.json").read_text(encoding="utf-8"))
_VALIDATOR = Draft202012Validator(_SCHEMA)
MAX_CONTROL_BYTES = 4096


class InvalidMessage(ValueError):
    def __init__(self, interaction_id: str | None = None) -> None:
        super().__init__("Invalid voice protocol message")
        self.interaction_id = interaction_id


def _object_without_duplicates(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON member")
        result[key] = value
    return result


def _reject_constant(_value: str) -> None:
    raise ValueError("Non-standard JSON number")


def _interaction_id(value: Any) -> str | None:
    if not isinstance(value, dict):
        return None
    candidate = value.get("interaction_id")
    if not isinstance(candidate, str):
        return None
    try:
        parsed = UUID(candidate)
    except ValueError:
        return None
    if parsed.version != 4 or str(parsed) != candidate:
        return None
    return candidate


def decode_control(text: str) -> dict[str, Any]:
    try:
        if len(text.encode("utf-8")) > MAX_CONTROL_BYTES:
            raise InvalidMessage()
        message = json.loads(
            text,
            object_pairs_hook=_object_without_duplicates,
            parse_constant=_reject_constant,
        )
    except (UnicodeEncodeError, ValueError, RecursionError) as error:
        raise InvalidMessage() from error
    if not _VALIDATOR.is_valid(message):
        raise InvalidMessage(_interaction_id(message))
    return message
