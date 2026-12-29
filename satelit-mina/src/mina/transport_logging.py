"""Redact WebSocket diagnostics that could otherwise include PCM payloads."""

import logging


class _RedactTransportLog(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.msg = "WebSocket transport diagnostic; details omitted"
        record.args = ()
        record.exc_info = None
        record.exc_text = None
        record.stack_info = None
        return True


transport_logger = logging.getLogger("mina.voice_transport")
transport_logger.addFilter(_RedactTransportLog())
