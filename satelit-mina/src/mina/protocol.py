import json
import logging
from pathlib import Path
from typing import Optional, TextIO

from mina import Core
from mina.output import OutputDeliveryError, TeeTextOutput

MAX_MESSAGE_BYTES = 65536
logger = logging.getLogger(__name__)
_INVALID_RESPONSE = "Mina service returned an invalid response"
_INVALID_REQUEST_LOG = "Rejected invalid text request"
_INVALID_REQUEST_RESPONSE = b'{"error":"Invalid request"}\n'


class _Response:
    def __init__(self) -> None:
        self.value: Optional[str] = None

    def send(self, response: str) -> None:
        self.value = response


def encode_request(text: str) -> bytes:
    message = json.dumps({"text": text}, ensure_ascii=False).encode("utf-8") + b"\n"
    if len(message) > MAX_MESSAGE_BYTES:
        raise ValueError("Text request is too large")
    return message


def decode_response(message: bytes) -> str:
    try:
        response = json.loads(message.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise RuntimeError(_INVALID_RESPONSE) from error

    if not isinstance(response, dict):
        raise RuntimeError(_INVALID_RESPONSE)
    if "error" in response:
        raise RuntimeError(str(response["error"]))
    result = response.get("response")
    if not isinstance(result, str):
        raise RuntimeError(_INVALID_RESPONSE)
    return result


def process_request(
    message: bytes,
    *,
    output_log_path: Optional[Path] = None,
    stdout: Optional[TextIO] = None,
) -> bytes:
    if len(message) > MAX_MESSAGE_BYTES or not message.endswith(b"\n"):
        logger.warning(_INVALID_REQUEST_LOG)
        return _INVALID_REQUEST_RESPONSE

    try:
        request = json.loads(message.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        logger.warning(_INVALID_REQUEST_LOG)
        return _INVALID_REQUEST_RESPONSE

    if not isinstance(request, dict) or not isinstance(request.get("text"), str):
        logger.warning(_INVALID_REQUEST_LOG)
        return _INVALID_REQUEST_RESPONSE

    output = _Response()
    try:
        Core(
            TeeTextOutput(
                output,
                log_path=output_log_path,
                stdout=stdout,
            )
        ).submit(request["text"])
    except OutputDeliveryError:
        logger.exception("Failed to deliver Core response")
        return b'{"error":"Response delivery failed"}\n'
    logger.info("Processed text request")
    return json.dumps({"response": output.value}, ensure_ascii=False).encode("utf-8") + b"\n"
