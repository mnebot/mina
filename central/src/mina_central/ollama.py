"""Bounded streaming requests to Ollama on the local PC only."""

from collections.abc import AsyncIterator
import json

import httpx


_MAX_MESSAGES = 40
_MAX_CONTEXT_CHARS = 16000
_MAX_LINE_BYTES = 65536


class OllamaError(RuntimeError):
    pass


def _read_line(line: bytes) -> tuple[str, bool]:
    try:
        entry = json.loads(line)
    except (ValueError, UnicodeDecodeError):
        raise OllamaError("Invalid Ollama response") from None
    if not isinstance(entry, dict) or "error" in entry:
        raise OllamaError("Ollama could not generate a response")
    message = entry.get("message")
    done = entry.get("done")
    if (
        not isinstance(message, dict)
        or not isinstance(message.get("content"), str)
        or not isinstance(done, bool)
    ):
        raise OllamaError("Invalid Ollama response")
    return message["content"], done


class LocalOllama:
    def __init__(
        self, model: str = "catala", *, transport: httpx.AsyncBaseTransport | None = None,
        disable_thinking: bool = False,
    ) -> None:
        if not model or model != model.strip():
            raise ValueError("A local Ollama model name is required")
        self._model = model
        self._transport = transport
        self._disable_thinking = disable_thinking

    async def stream(self, messages: list[dict[str, str]]) -> AsyncIterator[str]:
        if (
            not messages
            or len(messages) > _MAX_MESSAGES
            or any(
                set(message) != {"role", "content"}
                or message["role"] not in {"system", "user", "assistant"}
                or not isinstance(message["content"], str)
                or not message["content"].strip()
                for message in messages
            )
            or sum(len(message["content"]) for message in messages) > _MAX_CONTEXT_CHARS
        ):
            raise OllamaError("Invalid or oversized conversation context")

        payload: dict[str, object] = {"model": self._model, "messages": messages, "stream": True}
        if self._disable_thinking:
            payload["think"] = False
        try:
            async with httpx.AsyncClient(
                base_url="http://127.0.0.1:11434",
                trust_env=False,
                transport=self._transport,
                timeout=httpx.Timeout(30.0, read=120.0),
            ) as client:
                async with client.stream("POST", "/api/chat", json=payload) as response:
                    response.raise_for_status()
                    pending = bytearray()
                    complete = False
                    has_text = False
                    async for chunk in response.aiter_bytes():
                        for offset in range(0, len(chunk), 4096):
                            pending.extend(chunk[offset : offset + 4096])
                            while b"\n" in pending:
                                line, _, remaining = pending.partition(b"\n")
                                pending = bytearray(remaining)
                                if len(line) > _MAX_LINE_BYTES:
                                    raise OllamaError("Ollama response exceeds the limit")
                                if not line.strip():
                                    continue
                                content, complete = _read_line(line)
                                if content:
                                    has_text = has_text or bool(content.strip())
                                    yield content
                                if complete:
                                    break
                            if complete:
                                break
                            if len(pending) > _MAX_LINE_BYTES:
                                raise OllamaError("Ollama response exceeds the limit")
                        if complete:
                            break
                    if not complete and pending.strip():
                        content, complete = _read_line(pending)
                        if content:
                            has_text = has_text or bool(content.strip())
                            yield content
                    if not complete:
                        raise OllamaError("Ollama response ended before completion")
                    if not has_text:
                        raise OllamaError("Ollama returned no text")
        except httpx.HTTPError:
            raise OllamaError("Local Ollama is unavailable") from None
