import asyncio
import json

import httpx
import pytest

from mina_central.ollama import LocalOllama, OllamaError


MESSAGES = [{"role": "user", "content": "Bon dia"}]


def test_streams_first_fragment_before_completion_and_uses_local_ollama() -> None:
    async def run() -> None:
        release = asyncio.Event()
        requests = []

        class GatedStream(httpx.AsyncByteStream):
            async def __aiter__(self):
                yield b'{"message":{"content":"Bon "},"done":false}\n'
                await release.wait()
                yield b'{"message":{"content":"dia"},"done":true}'

        def respond(request):
            requests.append(request)
            return httpx.Response(200, stream=GatedStream())

        ollama = LocalOllama(transport=httpx.MockTransport(respond))
        stream = ollama.stream(MESSAGES)
        assert await asyncio.wait_for(anext(stream), 1) == "Bon "
        release.set()
        assert await asyncio.wait_for(anext(stream), 1) == "dia"
        with pytest.raises(StopAsyncIteration):
            await anext(stream)
        assert str(requests[0].url) == "http://127.0.0.1:11434/api/chat"
        payload = json.loads(requests[0].content)
        assert payload["model"] == "catala"
        assert payload["messages"] == MESSAGES
        assert payload["stream"] is True

    asyncio.run(run())


def test_disabling_thinking_is_sent_to_ollama() -> None:
    async def run() -> None:
        requests = []

        def respond(request):
            requests.append(json.loads(request.content))
            return httpx.Response(200, content=b'{"message":{"content":"Bon dia"},"done":true}\n')

        ollama = LocalOllama(transport=httpx.MockTransport(respond), disable_thinking=True)
        assert [part async for part in ollama.stream(MESSAGES)] == ["Bon dia"]
        assert requests[0]["think"] is False

    asyncio.run(run())


def test_options_keep_alive_and_stats_callback() -> None:
    async def run() -> None:
        requests = []
        observed_stats = []

        def respond(request):
            requests.append(json.loads(request.content))
            body = (
                b'{"message":{"content":"Hola "},"done":false}\n'
                b'{"message":{"content":"mon."},"done":true,'
                b'"load_duration":12500000,"prompt_eval_count":18,'
                b'"prompt_eval_duration":42000000,"eval_count":4,'
                b'"eval_duration":88000000,"total_duration":142500000,'
                b'"done_reason":"stop"}\n'
            )
            return httpx.Response(200, content=body)

        ollama = LocalOllama(
            transport=httpx.MockTransport(respond),
            options={"num_ctx": 1024, "num_thread": 4, "temperature": 0.2},
            keep_alive="30m",
        )
        parts = [part async for part in ollama.stream(MESSAGES, on_stats=observed_stats.append)]
        assert parts == ["Hola ", "mon."]
        assert requests[0]["options"] == {"num_ctx": 1024, "num_thread": 4, "temperature": 0.2}
        assert requests[0]["keep_alive"] == "30m"
        assert len(observed_stats) == 1
        stats = observed_stats[0]
        assert stats.load_duration_ns == 12500000
        assert stats.prompt_eval_count == 18
        assert stats.prompt_eval_duration_ns == 42000000
        assert stats.eval_count == 4
        assert stats.eval_duration_ns == 88000000
        assert stats.total_duration_ns == 142500000
        assert stats.done_reason == "stop"

    asyncio.run(run())


def test_keep_alive_integer_and_invalid_options_validation() -> None:
    async def run() -> None:
        requests = []

        def respond(request):
            requests.append(json.loads(request.content))
            return httpx.Response(200, content=b'{"message":{"content":"Ok"},"done":true}\n')

        ollama = LocalOllama(transport=httpx.MockTransport(respond), keep_alive="-1")
        assert [part async for part in ollama.stream(MESSAGES)] == ["Ok"]
        assert requests[0]["keep_alive"] == -1

    asyncio.run(run())
    with pytest.raises(ValueError, match="JSON object"):
        LocalOllama(options=["bad"])  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="non-empty strings"):
        LocalOllama(options={"": 1})
    with pytest.raises(ValueError, match="keep_alive"):
        LocalOllama(keep_alive=True)  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="keep_alive"):
        LocalOllama(keep_alive="   ")


@pytest.mark.parametrize(
    "body",
    [
        b'{"message":{"content":"partial"},"done":false}\n',
        b'{"message":{"content":""},"done":true}\n',
        b'{"error":"private model output"}\n',
        b'not-json\n',
        b"x" * 65537,
    ],
)
def test_incomplete_empty_and_invalid_responses_are_errors(body: bytes) -> None:
    async def run() -> None:
        ollama = LocalOllama(
            transport=httpx.MockTransport(lambda request: httpx.Response(200, content=body))
        )
        with pytest.raises(OllamaError) as error:
            async for _ in ollama.stream(MESSAGES):
                pass
        assert "private model output" not in str(error.value)

    asyncio.run(run())


def test_unavailable_ollama_is_reported() -> None:
    async def run() -> None:
        def unavailable(request):
            raise httpx.ConnectError("private", request=request)

        ollama = LocalOllama(transport=httpx.MockTransport(unavailable))
        with pytest.raises(OllamaError, match="Local Ollama is unavailable"):
            async for _ in ollama.stream(MESSAGES):
                pass

    asyncio.run(run())


def test_empty_or_oversized_context_never_reaches_ollama() -> None:
    async def run() -> None:
        def unexpected(request):
            pytest.fail("Invalid context reached Ollama")

        ollama = LocalOllama(transport=httpx.MockTransport(unexpected))
        for messages in ([], [{"role": "user", "content": "x" * 16001}]):
            with pytest.raises(OllamaError):
                async for _ in ollama.stream(messages):
                    pass

    asyncio.run(run())


def test_cancellation_closes_the_stream() -> None:
    async def run() -> None:
        waiting = asyncio.Event()
        closed = asyncio.Event()

        class BlockingStream(httpx.AsyncByteStream):
            async def __aiter__(self):
                try:
                    yield b'{"message":{"content":"one"},"done":false}\n'
                    waiting.set()
                    await asyncio.Event().wait()
                finally:
                    closed.set()

        ollama = LocalOllama(
            transport=httpx.MockTransport(lambda request: httpx.Response(200, stream=BlockingStream()))
        )
        stream = ollama.stream(MESSAGES)
        assert await anext(stream) == "one"
        task = asyncio.create_task(anext(stream))
        await asyncio.wait_for(waiting.wait(), 1)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert closed.is_set()

    asyncio.run(run())
