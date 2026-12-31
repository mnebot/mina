import asyncio
import json
from pathlib import Path

import httpx

from mina_central import benchmark


REPO_BENCHMARKS = Path(__file__).resolve().parents[1] / "benchmarks"


def test_bundled_prompts_and_configs_are_valid() -> None:
    prompts = benchmark.load_prompts(REPO_BENCHMARKS / "prompts.json")
    configs = benchmark.load_configs(REPO_BENCHMARKS / "configs.example.json")
    assert len(prompts["conversation"]) >= 5
    assert len(prompts["actions"]["cases"]) >= 5
    assert configs and all(config.name and config.model for config in configs)


def test_skips_missing_models_and_excludes_warmup_from_metrics() -> None:
    chat_calls: list[dict[str, object]] = []

    def respond(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": "catala:latest"}]})
        payload = json.loads(request.content)
        chat_calls.append(payload)
        call_index = len(chat_calls)
        if call_index == 1:
            # Warm-up: intentionally huge load_duration so exclusion is obvious.
            body = (
                b'{"message":{"content":"Warmup."},"done":true,'
                b'"load_duration":999000000,"prompt_eval_count":10,'
                b'"prompt_eval_duration":50000000,"eval_count":2,'
                b'"eval_duration":50000000,"total_duration":1099000000,'
                b'"done_reason":"stop"}\n'
            )
        else:
            body = (
                b'{"message":{"content":"**Hola** :) "},"done":false}\n'
                b'{"message":{"content":"Tot be."},"done":true,'
                b'"load_duration":5000000,"prompt_eval_count":12,'
                b'"prompt_eval_duration":20000000,"eval_count":6,'
                b'"eval_duration":100000000,"total_duration":125000000,'
                b'"done_reason":"length"}\n'
            )
        return httpx.Response(200, content=body)

    configs = [
        benchmark.BenchmarkConfig(name="present", model="catala", options={"num_thread": 4}),
        benchmark.BenchmarkConfig(name="missing", model="does-not-exist:1b"),
    ]
    prompts = {
        "conversation": [{"id": "p1", "category": "curta", "prompt": "Hola"}],
        "actions": {},
    }

    report = asyncio.run(
        benchmark.run_benchmark(
            configs,
            prompts,
            track="conversation",
            warmup=1,
            repeat=1,
            transport=httpx.MockTransport(respond),
        )
    )

    assert len(chat_calls) == 2
    assert chat_calls[0]["options"] == {"num_thread": 4}
    present, missing = report["configs"]
    assert present["status"] == "completed"
    assert missing["status"] == "unavailable"
    assert missing["conversation_results"] == []

    summary = present["conversation_summary"]
    assert summary["count"] == 1
    assert summary["load_duration_ms"]["median"] == 5.0
    assert summary["tokens_per_second"]["median"] == 60.0
    assert summary["truncated_count"] == 1
    assert summary["markdown_count"] == 1
    assert summary["emoji_count"] == 1
    assert summary["first_pcm_ms"]["median"] is None

    result = present["conversation_results"][0]
    assert result["ttft_ms"] is not None
    assert result["ttfss_ms"] is not None
    assert result["done_reason"] == "length"


def test_action_tracks_validate_json_false_positives_and_unsupported_tools() -> None:
    prompts = benchmark.load_prompts(REPO_BENCHMARKS / "prompts.json")
    prompts["conversation"] = []
    prompts["actions"]["cases"] = [
        {
            "id": "spotify",
            "prompt": "Posa Manel a Spotify.",
            "expected_actions": [{"name": "play_spotify", "arguments": {"query": "Manel"}}],
            "expect_no_action": False,
        },
        {
            "id": "question",
            "prompt": "Per que plou?",
            "expected_actions": [],
            "expect_no_action": True,
        },
    ]

    def respond(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/tags":
            return httpx.Response(
                200,
                json={"models": [{"name": "model-json:latest"}, {"name": "model-tools:latest"}]},
            )
        payload = json.loads(request.content)
        model = payload["model"]
        user_text = payload["messages"][-1]["content"]
        if "tools" in payload:
            if model == "model-json":
                return httpx.Response(400, text="model does not support tools")
            if "Spotify" in user_text:
                return httpx.Response(
                    200,
                    json={
                        "message": {
                            "content": "Ara poso Manel.",
                            "tool_calls": [
                                {
                                    "function": {
                                        "name": "play_spotify",
                                        "arguments": {"query": "Manel"},
                                    }
                                }
                            ],
                        },
                        "done": True,
                        "done_reason": "stop",
                    },
                )
            return httpx.Response(
                200,
                json={
                    "message": {"content": "Perque es condensa el vapor d'aigua."},
                    "done": True,
                    "done_reason": "stop",
                },
            )
        # actions-json mode
        if "Spotify" in user_text:
            content = json.dumps(
                {
                    "speech": "Ara poso Manel.",
                    "actions": [{"name": "play_spotify", "arguments": {"query": "Manel"}}],
                }
            )
        else:
            # Trigger a false positive on the pure conversational question.
            content = json.dumps(
                {
                    "speech": "Fent un ball.",
                    "actions": [{"name": "dance", "arguments": {}}],
                }
            )
        return httpx.Response(
            200,
            json={
                "message": {"content": content},
                "done": True,
                "done_reason": "stop",
                "prompt_eval_duration": 15000000,
            },
        )

    configs = [
        benchmark.BenchmarkConfig(name="json-only", model="model-json"),
        benchmark.BenchmarkConfig(name="with-tools", model="model-tools"),
    ]
    report = asyncio.run(
        benchmark.run_benchmark(
            configs,
            prompts,
            track="all",
            warmup=0,
            repeat=1,
            transport=httpx.MockTransport(respond),
        )
    )

    json_cfg, tools_cfg = report["configs"]
    assert json_cfg["actions_summary"]["actions-json"]["schema_valid_count"] == 2
    assert json_cfg["actions_summary"]["actions-json"]["action_match_count"] == 1
    assert json_cfg["actions_summary"]["actions-json"]["false_positive_count"] == 1
    assert json_cfg["actions_summary"]["actions-tools"]["unsupported_count"] == 2

    assert tools_cfg["actions_summary"]["actions-tools"]["action_match_count"] == 2
    assert tools_cfg["actions_summary"]["actions-tools"]["false_positive_count"] == 0

    table = benchmark.format_summary_table(report)
    markdown = benchmark.format_markdown_report(report)
    assert "json-only" in table and "unsup" in table
    assert "with-tools" in table and "2/2" in table
    assert "# Informe de benchmark Ollama" in markdown


def test_speech_timer_hook_sets_first_pcm_without_piper() -> None:
    class FakeTimer:
        def __init__(self) -> None:
            self.seen: list[str] = []

        def first_pcm_ms(self, text: str) -> float | None:
            self.seen.append(text)
            return 42.5

    def respond(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": "catala:latest"}]})
        return httpx.Response(
            200,
            content=b'{"message":{"content":"Bon dia."},"done":true,"done_reason":"stop"}\n',
        )

    timer = FakeTimer()
    report = asyncio.run(
        benchmark.run_benchmark(
            [benchmark.BenchmarkConfig(name="catala", model="catala")],
            {"conversation": [{"id": "c1", "prompt": "Hola"}]},
            track="conversation",
            warmup=0,
            repeat=1,
            transport=httpx.MockTransport(respond),
            speech_timer=timer,
        )
    )
    assert timer.seen == ["Bon dia."]
    assert report["configs"][0]["conversation_summary"]["first_pcm_ms"]["median"] == 42.5


def test_cli_writes_json_and_markdown_reports(monkeypatch, tmp_path: Path) -> None:
    output_json = tmp_path / "out.json"
    output_md = tmp_path / "out.md"

    async def fake_run(configs, prompts, **kwargs):
        return {
            "ollama_base_url": "http://127.0.0.1:11434",
            "track": kwargs["track"],
            "warmup": kwargs["warmup"],
            "repeat": kwargs["repeat"],
            "available_models": ["catala:latest"],
            "configs": [
                {
                    "config": {"name": "catala", "model": "catala"},
                    "status": "completed",
                    "conversation_summary": {},
                    "conversation_results": [],
                    "actions_summary": {},
                    "actions_results": [],
                }
            ],
        }

    monkeypatch.setattr(benchmark, "run_benchmark", fake_run)
    exit_code = benchmark.main(
        [
            "--prompts",
            str(REPO_BENCHMARKS / "prompts.json"),
            "--configs",
            str(REPO_BENCHMARKS / "configs.example.json"),
            "--track",
            "conversation",
            "--warmup",
            "0",
            "--repeat",
            "1",
            "--output",
            str(output_json),
            "--markdown-output",
            str(output_md),
        ]
    )
    assert exit_code == 0
    assert json.loads(output_json.read_text(encoding="utf-8"))["track"] == "conversation"
    assert "Informe de benchmark Ollama" in output_md.read_text(encoding="utf-8")
