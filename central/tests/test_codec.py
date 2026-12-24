import pytest

from mina_central.codec import InvalidMessage, decode_control


ID = "550e8400-e29b-41d4-a716-446655440000"


def test_valid_control_is_decoded() -> None:
    message = decode_control(f'{{"version":1,"type":"interaction.start","interaction_id":"{ID}"}}')
    assert message["interaction_id"] == ID


@pytest.mark.parametrize(
    "text",
    [
        '{"version":1,"version":1}',
        '{"private":NaN}',
        " " * 4097,
        "\ud800",
        "[]",
        "not json",
    ],
)
def test_invalid_or_oversized_messages_are_rejected_without_private_details(text: str) -> None:
    with pytest.raises(InvalidMessage) as error:
        decode_control(text)
    assert str(error.value) == "Invalid voice protocol message"
    assert error.value.interaction_id is None


def test_invalid_shape_reports_only_a_valid_interaction_id() -> None:
    with pytest.raises(InvalidMessage) as error:
        decode_control(f'{{"version":2,"type":"interaction.start","interaction_id":"{ID}"}}')
    assert error.value.interaction_id == ID
