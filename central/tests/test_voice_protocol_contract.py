import json
import re
from pathlib import Path

from jsonschema import Draft202012Validator
import pytest


PROTOCOL = Path(__file__).resolve().parents[1] / "protocol"
SCHEMA = PROTOCOL.parent / "src" / "mina_central" / "voice.schema.json"
INTERACTION_ID = "550e8400-e29b-41d4-a716-446655440000"


@pytest.fixture(scope="module")
def validator() -> Draft202012Validator:
    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema)


@pytest.mark.parametrize(
    "message",
    [
        {"version": 1, "type": "interaction.start", "interaction_id": INTERACTION_ID},
        {
            "version": 1,
            "type": "audio.chunk",
            "interaction_id": INTERACTION_ID,
            "stream": "input",
            "sequence": 0,
            "byte_length": 640,
        },
        {"version": 1, "type": "input.end", "interaction_id": INTERACTION_ID},
        {
            "version": 1,
            "type": "audio.output.start",
            "interaction_id": INTERACTION_ID,
            "sample_rate_hz": 22050,
            "channels": 1,
            "encoding": "pcm_s16le",
        },
        {
            "version": 1,
            "type": "audio.chunk",
            "interaction_id": INTERACTION_ID,
            "stream": "output",
            "sequence": 1,
            "byte_length": 32000,
        },
        {"version": 1, "type": "response.end", "interaction_id": INTERACTION_ID},
        {"version": 1, "type": "interaction.cancel", "interaction_id": INTERACTION_ID},
        {
            "version": 1,
            "type": "interaction.error",
            "interaction_id": INTERACTION_ID,
            "code": "stt_error",
        },
    ],
)
def test_control_message_shapes_are_valid(
    validator: Draft202012Validator, message: dict[str, object]
) -> None:
    assert validator.is_valid(message)


@pytest.mark.parametrize(
    "message",
    [
        {"version": 2, "type": "interaction.start", "interaction_id": INTERACTION_ID},
        {"version": True, "type": "interaction.start", "interaction_id": INTERACTION_ID},
        {"version": 1, "type": "interaction.start", "interaction_id": INTERACTION_ID + "\n"},
        {"version": 1, "type": "interaction.start", "interaction_id": "not-a-uuid"},
        {"version": 1, "type": "interaction.start"},
        {
            "version": 1,
            "type": "interaction.start",
            "interaction_id": INTERACTION_ID,
            "text": "private",
        },
        {"version": 1, "type": "unknown", "interaction_id": INTERACTION_ID},
        {
            "version": 1,
            "type": "audio.chunk",
            "interaction_id": INTERACTION_ID,
            "stream": "input",
            "sequence": -1,
            "byte_length": 640,
        },
        *[
            {
                "version": 1,
                "type": "audio.chunk",
                "interaction_id": INTERACTION_ID,
                "stream": "input",
                "sequence": 0,
                "byte_length": length,
            }
            for length in (0, 3, 32002)
        ],
        {
            "version": 1,
            "type": "audio.output.start",
            "interaction_id": INTERACTION_ID,
            "sample_rate_hz": 22050,
            "channels": 2,
            "encoding": "pcm_s16le",
        },
        {
            "version": 1,
            "type": "interaction.error",
            "interaction_id": INTERACTION_ID,
            "code": "private exception details",
        },
    ],
)
def test_invalid_control_messages_are_rejected(
    validator: Draft202012Validator, message: dict[str, object]
) -> None:
    assert not validator.is_valid(message)


def test_documented_example_matches_schema(validator: Draft202012Validator) -> None:
    documentation = (PROTOCOL / "README.md").read_text(encoding="utf-8")
    examples = re.findall(r"```json\n(.*?)\n```", documentation, flags=re.DOTALL)
    assert examples
    for example in examples:
        validator.validate(json.loads(example))
