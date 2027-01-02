"""Offline local Ollama benchmarking for Catalan voice and future action capability."""

from __future__ import annotations

import argparse
import asyncio
from dataclasses import asdict, dataclass, field
import json
import math
from pathlib import Path
import re
import time
from typing import Any, Protocol, Sequence

import httpx
import jsonschema

from mina_central.ollama import (
    OLLAMA_BASE_URL,
    OllamaError,
    OllamaStats,
    extract_stats,
    parse_keep_alive,
    validate_options,
)
from mina_central.pipeline import SYSTEM_PROMPT, ready_segment, strip_emoticons


_MARKDOWN_OR_LIST = re.compile(
    r"(\*\*|__|`|\*[^\s*]|^\s{0,3}#{1,6}\s|^\s*[-*•]\s|^\s*\d+\.\s)",
    re.MULTILINE,
)
_SENTENCE_SPLIT = re.compile(r"[.!?]+(?:\s+|$)|\n+")
_MAX_TAGS_BYTES = 2_000_000


class SpeechTimer(Protocol):
    """Optional hook for measuring first synthesized PCM latency in future TTS benchmarks."""

    def first_pcm_ms(self, text: str) -> float | None: ...


@dataclass(frozen=True)
class BenchmarkConfig:
    name: str
    model: str
    think: bool | None = None
    keep_alive: str | int | None = None
    options: dict[str, object] | None = None
    system: str | None = None


@dataclass
class ConversationCaseResult:
    prompt_id: str
    category: str
    repetition: int
    status: str
    error: str | None = None
    response_text: str = ""
    ttft_ms: float | None = None
    ttfss_ms: float | None = None
    first_pcm_ms: float | None = None
    total_ms: float | None = None
    load_duration_ms: float | None = None
    prompt_eval_count: int | None = None
    prompt_eval_duration_ms: float | None = None
    eval_count: int | None = None
    eval_duration_ms: float | None = None
    ollama_total_duration_ms: float | None = None
    tokens_per_second: float | None = None
    done_reason: str | None = None
    truncated: bool = False
    has_markdown_or_list: bool = False
    had_emoji_or_emoticon: bool = False
    empty_after_cleanup: bool = False
    sentence_count: int = 0
    word_count: int = 0
    char_count: int = 0


@dataclass
class ActionCaseResult:
    case_id: str
    track: str
    repetition: int
    status: str
    error: str | None = None
    total_ms: float | None = None
    load_duration_ms: float | None = None
    prompt_eval_count: int | None = None
    prompt_eval_duration_ms: float | None = None
    eval_count: int | None = None
    eval_duration_ms: float | None = None
    done_reason: str | None = None
    truncated: bool = False
    schema_valid: bool = False
    action_match: bool = False
    false_positive: bool = False
    speech_text: str = ""
    predicted_actions: list[dict[str, object]] = field(default_factory=list)
    raw_content: str = ""


def _ns_to_ms(value: int | None) -> float | None:
    if value is None:
        return None
    return round(value / 1_000_000, 2)


def _tokens_per_second(stats: OllamaStats) -> float | None:
    if (
        stats.eval_count is None
        or stats.eval_duration_ns is None
        or stats.eval_duration_ns <= 0
    ):
        return None
    return round(stats.eval_count / (stats.eval_duration_ns / 1_000_000_000), 2)


def _percentile(values: list[float], fraction: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    index = max(0, min(len(ordered) - 1, math.ceil(fraction * len(ordered)) - 1))
    return round(ordered[index], 2)


def _median(values: list[float]) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    middle = len(ordered) // 2
    if len(ordered) % 2 == 1:
        return round(ordered[middle], 2)
    return round((ordered[middle - 1] + ordered[middle]) / 2, 2)


def _stats_summary(values: list[float | None]) -> dict[str, float | None]:
    present = [value for value in values if value is not None]
    return {"median": _median(present), "p95": _percentile(present, 0.95)}


def analyze_speech_text(text: str) -> dict[str, object]:
    cleaned = strip_emoticons(text)
    stripped = cleaned.strip()
    sentences = [part for part in _SENTENCE_SPLIT.split(stripped) if part.strip()]
    return {
        "has_markdown_or_list": bool(_MARKDOWN_OR_LIST.search(text)),
        "had_emoji_or_emoticon": cleaned != text,
        "empty_after_cleanup": not bool(stripped),
        "sentence_count": len(sentences),
        "word_count": len(stripped.split()) if stripped else 0,
        "char_count": len(stripped),
    }


def _model_available(model: str, available_models: set[str]) -> bool:
    return model in available_models or (":" not in model and f"{model}:latest" in available_models)


async def list_local_models(
    *, transport: httpx.AsyncBaseTransport | None = None
) -> set[str]:
    async with httpx.AsyncClient(
        base_url=OLLAMA_BASE_URL,
        trust_env=False,
        transport=transport,
        timeout=httpx.Timeout(10.0),
    ) as client:
        response = await client.get("/api/tags")
        response.raise_for_status()
        body = response.content
        if len(body) > _MAX_TAGS_BYTES:
            raise OllamaError("Local Ollama model list exceeds the limit")
        payload = json.loads(body)
    if not isinstance(payload, dict) or not isinstance(payload.get("models"), list):
        raise OllamaError("Local Ollama returned an invalid model list")
    return {
        entry["name"]
        for entry in payload["models"]
        if isinstance(entry, dict) and isinstance(entry.get("name"), str)
    }


def load_configs(path: Path) -> list[BenchmarkConfig]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, list) or not payload:
        raise ValueError("Benchmark configs file must be a non-empty JSON array")
    configs: list[BenchmarkConfig] = []
    seen_names: set[str] = set()
    for item in payload:
        if not isinstance(item, dict):
            raise ValueError("Each benchmark config must be a JSON object")
        name = item.get("name")
        model = item.get("model")
        if not isinstance(name, str) or not name.strip():
            raise ValueError("Each benchmark config requires a non-empty 'name'")
        if name in seen_names:
            raise ValueError(f"Duplicate benchmark config name: {name}")
        if not isinstance(model, str) or not model.strip() or model != model.strip():
            raise ValueError(f"Config {name!r} requires a valid local 'model' name")
        think = item.get("think")
        if think is not None and not isinstance(think, bool):
            raise ValueError(f"Config {name!r} field 'think' must be a boolean")
        keep_alive = (
            parse_keep_alive(item["keep_alive"])
            if "keep_alive" in item and item["keep_alive"] is not None
            else None
        )
        options = (
            validate_options(item["options"])
            if "options" in item and item["options"] is not None
            else None
        )
        system = item.get("system")
        if system is not None and (not isinstance(system, str) or not system.strip()):
            raise ValueError(f"Config {name!r} field 'system' must be a non-empty string")
        seen_names.add(name)
        configs.append(
            BenchmarkConfig(
                name=name,
                model=model,
                think=think,
                keep_alive=keep_alive,
                options=options,
                system=system,
            )
        )
    return configs


def load_prompts(path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("Benchmark prompts file must be a JSON object")
    if "conversation" in payload and not isinstance(payload["conversation"], list):
        raise ValueError("'conversation' must be a JSON array")
    if "actions" in payload and not isinstance(payload["actions"], dict):
        raise ValueError("'actions' must be a JSON object")
    return payload


def _base_payload(config: BenchmarkConfig, messages: list[dict[str, str]], *, stream: bool) -> dict[str, object]:
    payload: dict[str, object] = {
        "model": config.model,
        "messages": messages,
        "stream": stream,
    }
    if config.think is not None:
        payload["think"] = config.think
    if config.keep_alive is not None:
        payload["keep_alive"] = config.keep_alive
    if config.options is not None:
        payload["options"] = config.options
    return payload


async def run_conversation_case(
    client: httpx.AsyncClient,
    config: BenchmarkConfig,
    prompt_entry: dict[str, Any],
    *,
    repetition: int,
    speech_timer: SpeechTimer | None = None,
) -> ConversationCaseResult:
    prompt_id = str(prompt_entry["id"])
    category = str(prompt_entry.get("category", "general"))
    user_text = str(prompt_entry["prompt"])
    system_text = config.system if config.system is not None else SYSTEM_PROMPT
    messages = [
        {"role": "system", "content": system_text},
        {"role": "user", "content": user_text},
    ]
    payload = _base_payload(config, messages, stream=True)
    began = time.monotonic()
    ttft_ms: float | None = None
    ttfss_ms: float | None = None
    first_pcm_ms: float | None = None
    first_segment_text: str | None = None
    pending = ""
    parts: list[str] = []
    stats = OllamaStats()
    try:
        async with client.stream("POST", "/api/chat", json=payload) as response:
            response.raise_for_status()
            buffer = bytearray()
            done = False
            async for chunk in response.aiter_bytes():
                buffer.extend(chunk)
                while b"\n" in buffer:
                    line, _, rest = buffer.partition(b"\n")
                    buffer = bytearray(rest)
                    if not line.strip():
                        continue
                    entry = json.loads(line)
                    if not isinstance(entry, dict) or "error" in entry:
                        raise OllamaError(str(entry.get("error", "Invalid response")))
                    message = entry.get("message")
                    fragment = message.get("content", "") if isinstance(message, dict) else ""
                    if isinstance(fragment, str) and fragment:
                        if ttft_ms is None:
                            ttft_ms = round((time.monotonic() - began) * 1000, 2)
                        parts.append(fragment)
                        pending += fragment
                        if ttfss_ms is None:
                            segment = ready_segment(pending)
                            if segment is not None:
                                cleaned = strip_emoticons(segment[0]).strip()
                                if cleaned:
                                    ttfss_ms = round((time.monotonic() - began) * 1000, 2)
                                    first_segment_text = cleaned
                    if entry.get("done") is True:
                        stats = extract_stats(entry)
                        done = True
                        break
                if done:
                    break
            if not done and buffer.strip():
                entry = json.loads(buffer)
                if isinstance(entry, dict):
                    message = entry.get("message")
                    fragment = message.get("content", "") if isinstance(message, dict) else ""
                    if isinstance(fragment, str) and fragment:
                        if ttft_ms is None:
                            ttft_ms = round((time.monotonic() - began) * 1000, 2)
                        parts.append(fragment)
                        pending += fragment
                    if entry.get("done") is True:
                        stats = extract_stats(entry)
                        done = True
            if not done:
                raise OllamaError("Ollama stream ended before completion")
    except (httpx.HTTPError, OllamaError, ValueError) as error:
        return ConversationCaseResult(
            prompt_id=prompt_id,
            category=category,
            repetition=repetition,
            status="error",
            error=str(error),
            total_ms=round((time.monotonic() - began) * 1000, 2),
        )

    total_ms = round((time.monotonic() - began) * 1000, 2)
    full_text = "".join(parts)
    if ttfss_ms is None:
        final_segment = ready_segment(pending, final=True)
        if final_segment is not None:
            cleaned = strip_emoticons(final_segment[0]).strip()
            if cleaned:
                ttfss_ms = total_ms
                first_segment_text = cleaned
    if speech_timer is not None and first_segment_text is not None:
        first_pcm_ms = speech_timer.first_pcm_ms(first_segment_text)

    heuristics = analyze_speech_text(full_text)
    return ConversationCaseResult(
        prompt_id=prompt_id,
        category=category,
        repetition=repetition,
        status="ok",
        response_text=full_text,
        ttft_ms=ttft_ms,
        ttfss_ms=ttfss_ms,
        first_pcm_ms=first_pcm_ms,
        total_ms=total_ms,
        load_duration_ms=_ns_to_ms(stats.load_duration_ns),
        prompt_eval_count=stats.prompt_eval_count,
        prompt_eval_duration_ms=_ns_to_ms(stats.prompt_eval_duration_ns),
        eval_count=stats.eval_count,
        eval_duration_ms=_ns_to_ms(stats.eval_duration_ns),
        ollama_total_duration_ms=_ns_to_ms(stats.total_duration_ns),
        tokens_per_second=_tokens_per_second(stats),
        done_reason=stats.done_reason,
        truncated=stats.done_reason == "length",
        has_markdown_or_list=bool(heuristics["has_markdown_or_list"]),
        had_emoji_or_emoticon=bool(heuristics["had_emoji_or_emoticon"]),
        empty_after_cleanup=bool(heuristics["empty_after_cleanup"]),
        sentence_count=int(heuristics["sentence_count"]),
        word_count=int(heuristics["word_count"]),
        char_count=int(heuristics["char_count"]),
    )


def _arguments_match(expected: dict[str, object], actual: dict[str, object]) -> bool:
    for key, expected_value in expected.items():
        if key not in actual:
            return False
        actual_value = actual[key]
        if isinstance(expected_value, str):
            if not isinstance(actual_value, str):
                return False
            if expected_value.casefold() not in actual_value.casefold():
                return False
        elif actual_value != expected_value:
            return False
    return True


def _actions_match(
    expected_actions: list[dict[str, object]],
    predicted_actions: list[dict[str, object]],
) -> bool:
    if len(expected_actions) != len(predicted_actions):
        return False
    unmatched = list(predicted_actions)
    for expected in expected_actions:
        expected_name = expected.get("name")
        expected_args = expected.get("arguments", {})
        if not isinstance(expected_args, dict):
            return False
        found_index = None
        for index, candidate in enumerate(unmatched):
            candidate_args = candidate.get("arguments", {})
            if (
                candidate.get("name") == expected_name
                and isinstance(candidate_args, dict)
                and _arguments_match(expected_args, candidate_args)
            ):
                found_index = index
                break
        if found_index is None:
            return False
        unmatched.pop(found_index)
    return True


def _parse_tool_calls(raw_calls: object) -> tuple[list[dict[str, object]], bool]:
    if raw_calls is None:
        return [], True
    if not isinstance(raw_calls, list):
        return [], False
    parsed: list[dict[str, object]] = []
    for item in raw_calls:
        if not isinstance(item, dict):
            return [], False
        function = item.get("function")
        if not isinstance(function, dict) or not isinstance(function.get("name"), str):
            return [], False
        arguments = function.get("arguments", {})
        if isinstance(arguments, str):
            try:
                arguments = json.loads(arguments)
            except ValueError:
                return [], False
        if not isinstance(arguments, dict):
            return [], False
        parsed.append({"name": function["name"], "arguments": arguments})
    return parsed, True


async def run_action_case(
    client: httpx.AsyncClient,
    config: BenchmarkConfig,
    action_suite: dict[str, Any],
    case: dict[str, Any],
    *,
    mode: str,
    repetition: int,
) -> ActionCaseResult:
    case_id = str(case["id"])
    expected_actions = list(case.get("expected_actions", []))
    expect_no_action = bool(case.get("expect_no_action", not expected_actions))
    system_text = str(action_suite.get("system", config.system or SYSTEM_PROMPT))
    messages = [
        {"role": "system", "content": system_text},
        {"role": "user", "content": str(case["prompt"])},
    ]
    payload = _base_payload(config, messages, stream=False)
    if mode == "actions-json":
        payload["format"] = action_suite["json_schema"]
    elif mode == "actions-tools":
        payload["tools"] = action_suite["tools"]
    else:
        raise ValueError(f"Unsupported action benchmark mode: {mode}")

    began = time.monotonic()
    try:
        response = await client.post("/api/chat", json=payload)
        if response.status_code >= 400:
            detail = response.text[:300]
            if mode == "actions-tools" and response.status_code == 400:
                return ActionCaseResult(
                    case_id=case_id,
                    track=mode,
                    repetition=repetition,
                    status="unsupported",
                    error=detail,
                    total_ms=round((time.monotonic() - began) * 1000, 2),
                )
            response.raise_for_status()
        entry = response.json()
    except (httpx.HTTPError, ValueError) as error:
        return ActionCaseResult(
            case_id=case_id,
            track=mode,
            repetition=repetition,
            status="error",
            error=str(error),
            total_ms=round((time.monotonic() - began) * 1000, 2),
        )

    total_ms = round((time.monotonic() - began) * 1000, 2)
    stats = extract_stats(entry) if isinstance(entry, dict) else OllamaStats()
    message = entry.get("message", {}) if isinstance(entry, dict) else {}
    raw_content = message.get("content", "") if isinstance(message, dict) else ""
    if not isinstance(raw_content, str):
        raw_content = ""
    truncated = stats.done_reason == "length"

    if mode == "actions-json":
        try:
            parsed = json.loads(raw_content)
        except ValueError as error:
            return ActionCaseResult(
                case_id=case_id,
                track=mode,
                repetition=repetition,
                status="invalid_json",
                error=str(error),
                total_ms=total_ms,
                load_duration_ms=_ns_to_ms(stats.load_duration_ns),
                prompt_eval_count=stats.prompt_eval_count,
                prompt_eval_duration_ms=_ns_to_ms(stats.prompt_eval_duration_ns),
                eval_count=stats.eval_count,
                eval_duration_ms=_ns_to_ms(stats.eval_duration_ns),
                done_reason=stats.done_reason,
                truncated=truncated,
                raw_content=raw_content,
            )
        try:
            jsonschema.validate(instance=parsed, schema=action_suite["json_schema"])
        except jsonschema.ValidationError as error:
            return ActionCaseResult(
                case_id=case_id,
                track=mode,
                repetition=repetition,
                status="schema_error",
                error=error.message,
                total_ms=total_ms,
                load_duration_ms=_ns_to_ms(stats.load_duration_ns),
                prompt_eval_count=stats.prompt_eval_count,
                prompt_eval_duration_ms=_ns_to_ms(stats.prompt_eval_duration_ns),
                eval_count=stats.eval_count,
                eval_duration_ms=_ns_to_ms(stats.eval_duration_ns),
                done_reason=stats.done_reason,
                truncated=truncated,
                raw_content=raw_content,
            )
        speech_text = parsed["speech"]
        predicted_actions = parsed["actions"]
        schema_valid = True
    else:
        raw_calls = message.get("tool_calls") if isinstance(message, dict) else None
        predicted_actions, calls_valid = _parse_tool_calls(raw_calls)
        if not calls_valid:
            return ActionCaseResult(
                case_id=case_id,
                track=mode,
                repetition=repetition,
                status="schema_error",
                error="Invalid tool_calls payload",
                total_ms=total_ms,
                load_duration_ms=_ns_to_ms(stats.load_duration_ns),
                prompt_eval_count=stats.prompt_eval_count,
                prompt_eval_duration_ms=_ns_to_ms(stats.prompt_eval_duration_ns),
                eval_count=stats.eval_count,
                eval_duration_ms=_ns_to_ms(stats.eval_duration_ns),
                done_reason=stats.done_reason,
                truncated=truncated,
                speech_text=raw_content,
                raw_content=raw_content,
            )
        speech_text = raw_content
        schema_valid = True

    false_positive = expect_no_action and len(predicted_actions) > 0
    action_match = _actions_match(expected_actions, predicted_actions)
    return ActionCaseResult(
        case_id=case_id,
        track=mode,
        repetition=repetition,
        status="ok",
        total_ms=total_ms,
        load_duration_ms=_ns_to_ms(stats.load_duration_ns),
        prompt_eval_count=stats.prompt_eval_count,
        prompt_eval_duration_ms=_ns_to_ms(stats.prompt_eval_duration_ns),
        eval_count=stats.eval_count,
        eval_duration_ms=_ns_to_ms(stats.eval_duration_ns),
        done_reason=stats.done_reason,
        truncated=truncated,
        schema_valid=schema_valid,
        action_match=action_match,
        false_positive=false_positive,
        speech_text=speech_text,
        predicted_actions=predicted_actions,
        raw_content=raw_content,
    )


def _aggregate_conversation(results: list[ConversationCaseResult]) -> dict[str, Any]:
    ok = [item for item in results if item.status == "ok"]
    return {
        "count": len(results),
        "ok_count": len(ok),
        "error_count": len(results) - len(ok),
        "ttft_ms": _stats_summary([item.ttft_ms for item in ok]),
        "ttfss_ms": _stats_summary([item.ttfss_ms for item in ok]),
        "first_pcm_ms": _stats_summary([item.first_pcm_ms for item in ok]),
        "total_ms": _stats_summary([item.total_ms for item in ok]),
        "load_duration_ms": _stats_summary([item.load_duration_ms for item in ok]),
        "prompt_eval_duration_ms": _stats_summary([item.prompt_eval_duration_ms for item in ok]),
        "eval_duration_ms": _stats_summary([item.eval_duration_ms for item in ok]),
        "tokens_per_second": _stats_summary([item.tokens_per_second for item in ok]),
        "truncated_count": sum(1 for item in ok if item.truncated),
        "markdown_count": sum(1 for item in ok if item.has_markdown_or_list),
        "emoji_count": sum(1 for item in ok if item.had_emoji_or_emoticon),
        "empty_count": sum(1 for item in ok if item.empty_after_cleanup),
    }


def _aggregate_actions(results: list[ActionCaseResult]) -> dict[str, Any]:
    if not results:
        return {}
    return {
        "count": len(results),
        "ok_count": sum(1 for item in results if item.status == "ok"),
        "unsupported_count": sum(1 for item in results if item.status == "unsupported"),
        "error_count": sum(
            1 for item in results if item.status in {"error", "invalid_json", "schema_error"}
        ),
        "schema_valid_count": sum(1 for item in results if item.schema_valid),
        "action_match_count": sum(1 for item in results if item.action_match),
        "false_positive_count": sum(1 for item in results if item.false_positive),
        "truncated_count": sum(1 for item in results if item.truncated),
        "total_ms": _stats_summary([item.total_ms for item in results if item.status == "ok"]),
        "prompt_eval_duration_ms": _stats_summary(
            [item.prompt_eval_duration_ms for item in results if item.status == "ok"]
        ),
    }


async def run_benchmark(
    configs: list[BenchmarkConfig],
    prompts: dict[str, Any],
    *,
    track: str = "all",
    warmup: int = 1,
    repeat: int = 1,
    transport: httpx.AsyncBaseTransport | None = None,
    speech_timer: SpeechTimer | None = None,
) -> dict[str, Any]:
    if warmup < 0:
        raise ValueError("warmup must not be negative")
    if repeat < 1:
        raise ValueError("repeat must be at least 1")
    tracks = (
        ("conversation", "actions-json", "actions-tools")
        if track == "all"
        else (track,)
    )
    available_models = await list_local_models(transport=transport)
    conversation_prompts = list(prompts.get("conversation", []))
    action_suite = prompts.get("actions", {})
    action_cases = list(action_suite.get("cases", [])) if isinstance(action_suite, dict) else []

    report_configs: list[dict[str, Any]] = []
    async with httpx.AsyncClient(
        base_url=OLLAMA_BASE_URL,
        trust_env=False,
        transport=transport,
        timeout=httpx.Timeout(30.0, read=180.0),
    ) as client:
        for config in configs:
            if not _model_available(config.model, available_models):
                report_configs.append(
                    {
                        "config": asdict(config),
                        "status": "unavailable",
                        "reason": f"Model not present in local Ollama /api/tags: {config.model}",
                        "conversation_summary": {},
                        "conversation_results": [],
                        "actions_summary": {},
                        "actions_results": [],
                    }
                )
                continue

            if warmup > 0 and conversation_prompts:
                for _ in range(warmup):
                    await run_conversation_case(
                        client,
                        config,
                        conversation_prompts[0],
                        repetition=0,
                    )

            conversation_results: list[ConversationCaseResult] = []
            if "conversation" in tracks:
                for repetition in range(1, repeat + 1):
                    for prompt_entry in conversation_prompts:
                        conversation_results.append(
                            await run_conversation_case(
                                client,
                                config,
                                prompt_entry,
                                repetition=repetition,
                                speech_timer=speech_timer,
                            )
                        )

            action_results: list[ActionCaseResult] = []
            action_modes = [mode for mode in ("actions-json", "actions-tools") if mode in tracks]
            for mode in action_modes:
                for repetition in range(1, repeat + 1):
                    for case in action_cases:
                        action_results.append(
                            await run_action_case(
                                client,
                                config,
                                action_suite,
                                case,
                                mode=mode,
                                repetition=repetition,
                            )
                        )

            actions_summary = {
                mode: _aggregate_actions([item for item in action_results if item.track == mode])
                for mode in action_modes
            }
            report_configs.append(
                {
                    "config": asdict(config),
                    "status": "completed",
                    "conversation_summary": (
                        _aggregate_conversation(conversation_results)
                        if "conversation" in tracks
                        else {}
                    ),
                    "conversation_results": [asdict(item) for item in conversation_results],
                    "actions_summary": actions_summary,
                    "actions_results": [asdict(item) for item in action_results],
                }
            )

    return {
        "ollama_base_url": OLLAMA_BASE_URL,
        "track": track,
        "warmup": warmup,
        "repeat": repeat,
        "available_models": sorted(available_models),
        "configs": report_configs,
    }


def _fmt(value: float | int | None) -> str:
    return "-" if value is None else str(value)


def format_summary_table(report: dict[str, Any]) -> str:
    lines = [
        "Config                   Status       TTFT(ms)  TTFSS(ms)  Total(ms)  tok/s  Trunc  MD  ActJSON  ActTools",
        "-----------------------  -----------  --------  ---------  ---------  -----  -----  --  -------  --------",
    ]
    for entry in report["configs"]:
        name = str(entry["config"]["name"])[:23]
        status = str(entry["status"])[:11]
        conv = entry.get("conversation_summary", {})
        actions = entry.get("actions_summary", {})
        ttft = _fmt(conv.get("ttft_ms", {}).get("median") if conv else None)
        ttfss = _fmt(conv.get("ttfss_ms", {}).get("median") if conv else None)
        total = _fmt(conv.get("total_ms", {}).get("median") if conv else None)
        tps = _fmt(conv.get("tokens_per_second", {}).get("median") if conv else None)
        trunc = _fmt(conv.get("truncated_count") if conv else None)
        md = _fmt(conv.get("markdown_count") if conv else None)
        act_json = actions.get("actions-json", {})
        act_tools = actions.get("actions-tools", {})
        json_score = (
            f"{act_json.get('action_match_count', 0)}/{act_json.get('count', 0)}"
            if act_json
            else "-"
        )
        if act_tools:
            if act_tools.get("unsupported_count", 0) == act_tools.get("count", 0):
                tools_score = "unsup"
            else:
                tools_score = f"{act_tools.get('action_match_count', 0)}/{act_tools.get('count', 0)}"
        else:
            tools_score = "-"
        lines.append(
            f"{name:<23}  {status:<11}  {ttft:>8}  {ttfss:>9}  {total:>9}  "
            f"{tps:>5}  {trunc:>5}  {md:>2}  {json_score:>7}  {tools_score:>8}"
        )
    return "\n".join(lines)


def format_markdown_report(report: dict[str, Any]) -> str:
    lines = [
        "# Informe de benchmark Ollama (Mina central)",
        "",
        f"- Ollama local: `{report['ollama_base_url']}`",
        f"- Track: `{report['track']}` | warm-up: `{report['warmup']}` | repeat: `{report['repeat']}`",
        "",
        "## Resum comparatiu",
        "",
        "```text",
        format_summary_table(report),
        "```",
        "",
    ]
    for entry in report["configs"]:
        name = entry["config"]["name"]
        model = entry["config"]["model"]
        lines.append(f"## {name} (`{model}`)")
        lines.append("")
        if entry["status"] != "completed":
            lines.append(f"Estat: `{entry['status']}` — {entry.get('reason', '')}")
            lines.append("")
            continue
        if entry["conversation_results"]:
            lines.append("### Conversa (sortides sintètiques)")
            lines.append("")
            for item in entry["conversation_results"]:
                lines.append(
                    f"- **{item['prompt_id']}** (rep {item['repetition']}, "
                    f"TTFT={_fmt(item['ttft_ms'])} ms, TTFSS={_fmt(item['ttfss_ms'])} ms, "
                    f"done={_fmt(item['done_reason'])}): {item['response_text'].strip()}"
                )
            lines.append("")
        if entry["actions_results"]:
            lines.append("### Sonda d'accions")
            lines.append("")
            for item in entry["actions_results"]:
                lines.append(
                    f"- **{item['track']} / {item['case_id']}** (status={item['status']}, "
                    f"match={item['action_match']}, fp={item['false_positive']}, "
                    f"trunc={item['truncated']}): `{item['predicted_actions']}`"
                )
            lines.append("")
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="mina-central-benchmark")
    parser.add_argument(
        "--prompts",
        type=Path,
        default=Path("benchmarks/prompts.json"),
        help="Path to the synthetic Catalan prompts JSON file",
    )
    parser.add_argument(
        "--configs",
        type=Path,
        default=Path("benchmarks/configs.example.json"),
        help="Path to the benchmark configurations JSON file",
    )
    parser.add_argument(
        "--track",
        choices=("conversation", "actions-json", "actions-tools", "all"),
        default="all",
        help="Which benchmark track(s) to execute",
    )
    parser.add_argument("--warmup", type=int, default=1, help="Warm-up runs excluded from metrics")
    parser.add_argument("--repeat", type=int, default=1, help="Timed repetitions per prompt/case")
    parser.add_argument("--output", type=Path, help="Optional JSON report output path")
    parser.add_argument("--markdown-output", type=Path, help="Optional Markdown report output path")
    arguments = parser.parse_args(argv)
    try:
        configs = load_configs(arguments.configs)
        prompts = load_prompts(arguments.prompts)
        report = asyncio.run(
            run_benchmark(
                configs,
                prompts,
                track=arguments.track,
                warmup=arguments.warmup,
                repeat=arguments.repeat,
            )
        )
    except (OSError, ValueError, httpx.HTTPError, OllamaError) as error:
        parser.exit(1, f"ERROR: {error}\n")

    print(format_summary_table(report))
    if arguments.output is not None:
        arguments.output.parent.mkdir(parents=True, exist_ok=True)
        arguments.output.write_text(
            json.dumps(report, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    if arguments.markdown_output is not None:
        arguments.markdown_output.parent.mkdir(parents=True, exist_ok=True)
        arguments.markdown_output.write_text(
            format_markdown_report(report),
            encoding="utf-8",
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
