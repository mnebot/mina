"""Bounded streaming requests to Ollama on the local PC only."""

from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass
import json
import re

import httpx


OLLAMA_BASE_URL = "http://127.0.0.1:11434"
_MAX_MESSAGES = 40
_MAX_CONTEXT_CHARS = 16000
_MAX_LINE_BYTES = 65536
_INTEGER_TEXT = re.compile(r"^-?\d+$")


class OllamaError(RuntimeError):
    pass


@dataclass(frozen=True)
class OllamaStats:
    load_duration_ns: int | None = None
    prompt_eval_count: int | None = None
    prompt_eval_duration_ns: int | None = None
    eval_count: int | None = None
    eval_duration_ns: int | None = None
    total_duration_ns: int | None = None
    done_reason: str | None = None

    def has_any(self) -> bool:
        return any(
            value is not None
            for value in (
                self.load_duration_ns,
                self.prompt_eval_count,
                self.prompt_eval_duration_ns,
                self.eval_count,
                self.eval_duration_ns,
                self.total_duration_ns,
                self.done_reason,
            )
        )


def _optional_int(entry: dict[str, object], key: str) -> int | None:
    value = entry.get(key)
    if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
        return value
    return None


def extract_stats(entry: dict[str, object]) -> OllamaStats:
    done_reason = entry.get("done_reason")
    return OllamaStats(
        load_duration_ns=_optional_int(entry, "load_duration"),
        prompt_eval_count=_optional_int(entry, "prompt_eval_count"),
        prompt_eval_duration_ns=_optional_int(entry, "prompt_eval_duration"),
        eval_count=_optional_int(entry, "eval_count"),
        eval_duration_ns=_optional_int(entry, "eval_duration"),
        total_duration_ns=_optional_int(entry, "total_duration"),
        done_reason=done_reason if isinstance(done_reason, str) and done_reason.strip() else None,
    )


def validate_options(options: object) -> dict[str, object]:
    if not isinstance(options, dict):
        raise ValueError("Ollama options must be a JSON object")
    for key in options:
        if not isinstance(key, str) or not key.strip():
            raise ValueError("Ollama option names must be non-empty strings")
    try:
        json.dumps(options, allow_nan=False)
    except (TypeError, ValueError):
        raise ValueError("Ollama options must contain valid JSON values") from None
    return dict(options)


def parse_keep_alive(value: object) -> str | int:
    if isinstance(value, bool):
        raise ValueError("Ollama keep_alive must be a duration string or integer seconds")
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        stripped = value.strip()
        if not stripped:
            raise ValueError("Ollama keep_alive must not be empty")
        if _INTEGER_TEXT.match(stripped):
            return int(stripped)
        return stripped
    raise ValueError("Ollama keep_alive must be a duration string or integer seconds")


def _read_line(line: bytes) -> tuple[str, bool, OllamaStats | None]:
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
    stats = extract_stats(entry) if done else None
    return message["content"], done, stats


class LocalOllama:
    def __init__(
        self,
        model: str = "catala",
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        disable_thinking: bool = False,
        options: dict[str, object] | None = None,
        keep_alive: str | int | None = None,
    ) -> None:
        if not model or model != model.strip():
            raise ValueError("A local Ollama model name is required")
        self._model = model
        self._transport = transport
        self._disable_thinking = disable_thinking
        self._options = validate_options(options) if options is not None else None
        self._keep_alive = parse_keep_alive(keep_alive) if keep_alive is not None else None

    async def stream(
        self,
        messages: list[dict[str, str]],
        *,
        on_stats: Callable[[OllamaStats], None] | None = None,
    ) -> AsyncIterator[str]:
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
        if self._options is not None:
            payload["options"] = self._options
        if self._keep_alive is not None:
            payload["keep_alive"] = self._keep_alive
        try:
            async with httpx.AsyncClient(
                base_url=OLLAMA_BASE_URL,
                trust_env=False,
                transport=self._transport,
                timeout=httpx.Timeout(30.0, read=120.0),
            ) as client:
                async with client.stream("POST", "/api/chat", json=payload) as response:
                    response.raise_for_status()
                    pending = bytearray()
                    complete = False
                    has_text = False
                    stats: OllamaStats | None = None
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
                                content, complete, line_stats = _read_line(line)
                                if content:
                                    has_text = has_text or bool(content.strip())
                                    yield content
                                if complete:
                                    stats = line_stats
                                    break
                            if complete:
                                break
                            if len(pending) > _MAX_LINE_BYTES:
                                raise OllamaError("Ollama response exceeds the limit")
                        if complete:
                            break
                    if not complete and pending.strip():
                        content, complete, line_stats = _read_line(pending)
                        if content:
                            has_text = has_text or bool(content.strip())
                            yield content
                        if complete:
                            stats = line_stats
                    if not complete:
                        raise OllamaError("Ollama response ended before completion")
                    if not has_text:
                        raise OllamaError("Ollama returned no text")
                    if on_stats is not None and stats is not None and stats.has_any():
                        on_stats(stats)
        except httpx.HTTPError:
            raise OllamaError("Local Ollama is unavailable") from None
