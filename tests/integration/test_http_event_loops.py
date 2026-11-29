"""An adapter's HTTP client survives the event loops of the code that calls it.

The command line, the evaluation scripts and the tests call ``asyncio.run`` more than once while one
container (and the HTTP client of its adapters) lives, and the container closes the client in yet
another loop. A pooled keep-alive connection is bound to the loop that opened it, so the second call
reused a connection of a closed loop and closing ended in ``RuntimeError: Event loop is closed``.
First seen in a real run against a hosted provider, where the answer was fine and the exit was not.
These tests use a real local HTTP/1.1 server with keep-alive, because an in-process transport has no
connection to bind.
"""

from __future__ import annotations

import asyncio
import json
import threading
from collections.abc import Callable, Coroutine, Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

import pytest

from rag_engine.chunking.tokens import HeuristicTokenCounter
from rag_engine.domain import EmbeddingModel, EmbeddingModelId
from rag_engine.embedding.ollama import OllamaEmbedder
from rag_engine.generation.streams import closing
from rag_engine.llm.ollama import OllamaChat
from rag_engine.llm.openai_compat import OpenAICompatChat
from rag_engine.ports import GenerationRequest
from tests.factories import T0, make_ids

pytestmark = [pytest.mark.integration, pytest.mark.allow_hosts(["127.0.0.1"])]

DIGEST = "b" * 64
IDS = make_ids()


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"  # keep-alive, like a hosted provider

    def log_message(self, *_: object) -> None:
        return

    def _send(self, body: bytes, kind: str = "application/json") -> None:
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        self._send(json.dumps({"models": [{"name": "m", "digest": DIGEST}]}).encode())

    def do_POST(self) -> None:
        raw = self.rfile.read(int(self.headers.get("Content-Length", "0")))
        body: dict[str, Any] = json.loads(raw or b"{}")
        if self.path.endswith("/chat/completions"):
            if body.get("stream") and body.get("messages", [{}])[-1].get("content") == "slow":
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Transfer-Encoding", "chunked")
                self.end_headers()
                first = {"choices": [{"delta": {"content": "he"}, "finish_reason": None}]}
                data = f"data: {json.dumps(first)}\n\n".encode()
                try:
                    self.wfile.write(f"{len(data):x}\r\n".encode() + data + b"\r\n")
                    self.wfile.flush()
                    threading.Event().wait(2.0)  # the client leaves long before this ends
                except OSError:
                    pass
                return
            if body.get("stream"):
                chunk = {"choices": [{"delta": {"content": "hello"}, "finish_reason": None}]}
                self._send(
                    f"data: {json.dumps(chunk)}\n\ndata: [DONE]\n\n".encode(), "text/event-stream"
                )
            else:
                reply: dict[str, Any] = {
                    "choices": [{"message": {"content": "hello"}, "finish_reason": "stop"}]
                }
                self._send(json.dumps(reply).encode())
        elif self.path == "/api/chat":
            reply = {"message": {"content": "hello"}, "done": True, "done_reason": "stop"}
            self._send(json.dumps(reply).encode())
        else:  # /api/embed
            self._send(
                json.dumps({"embeddings": [[1.0, 0.0, 0.0, 0.0]] * len(body["input"])}).encode()
            )


@pytest.fixture
def server() -> Iterator[str]:
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()
    httpd.server_close()


def request() -> GenerationRequest:
    return GenerationRequest(IDS.request_id(), "system", "prompt")


def embedder_model() -> EmbeddingModel:
    model_id = EmbeddingModelId.build(
        provider="ollama", name="m", revision=DIGEST, dimension=4, normalized=True,
        query_prefix="", document_prefix="",
    )  # fmt: skip
    return EmbeddingModel(
        id=model_id, provider="ollama", name="m", revision=DIGEST, dimension=4,
        normalized=True, max_input_tokens=128, created_at=T0,
    )  # fmt: skip


async def stream_once(chat: Any) -> None:
    async for _ in chat.stream(request()):
        pass


def make(kind: str, base: str) -> tuple[Any, Callable[[Any], Coroutine[Any, Any, object]], Any]:
    counter = HeuristicTokenCounter()
    if kind == "openai":
        chat: Any = OpenAICompatChat("m", base_url=base + "/v1", context_window=4096,
                                     max_new_tokens=64, counter=counter)  # fmt: skip
        return chat, lambda c: c.generate(request()), chat
    if kind == "openai-stream":
        chat = OpenAICompatChat("m", base_url=base + "/v1", context_window=4096,
                                max_new_tokens=64, counter=counter)  # fmt: skip
        return chat, stream_once, chat
    if kind == "ollama":
        chat = OllamaChat(
            "m", base_url=base, context_window=4096, max_new_tokens=64, counter=counter
        )
        return chat, lambda c: c.generate(request()), chat
    embedder = OllamaEmbedder(embedder_model(), base_url=base)
    return embedder, lambda e: e.embed_documents(["x"]), embedder


@pytest.mark.parametrize("kind", ["openai", "openai-stream", "ollama", "ollama-embedding"])
def test_several_event_loops_and_a_close_in_another_one_work(server: str, kind: str) -> None:
    adapter, call, closer = make(kind, server)
    for _ in range(3):  # three loops, as three asyncio.run calls of one process
        asyncio.run(call(adapter))
    asyncio.run(closer.aclose())  # and the close, in a fourth loop, like the container's finally


def chat_for(server: str) -> OpenAICompatChat:
    return OpenAICompatChat("m", base_url=server + "/v1", context_window=4096, max_new_tokens=64,
                            counter=HeuristicTokenCounter())  # fmt: skip


def test_a_cancelled_stream_leaves_the_adapter_usable_in_the_next_loop(server: str) -> None:
    chat = chat_for(server)

    async def cancel_while_reading() -> None:
        started = asyncio.Event()

        async def read() -> None:
            slow = GenerationRequest(IDS.request_id(), "system", "slow")
            async with closing(chat.stream(slow)) as deltas:
                async for _ in deltas:
                    started.set()
                    await asyncio.sleep(30)  # the cancellation lands here, outside the stream

        task = asyncio.create_task(read())
        await asyncio.wait_for(started.wait(), 10)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(cancel_while_reading())
    asyncio.run(chat.generate(request()))
    asyncio.run(chat.aclose())


def test_a_consumer_that_leaves_a_pipeline_stream_early_closes_the_model_stream(
    server: str,
) -> None:
    chat = chat_for(server)

    async def leave_early() -> None:
        async with closing(chat.stream(GenerationRequest(IDS.request_id(), "system", "slow"))) as s:
            async for _ in s:
                break  # the stream is closed here, in this loop, not by the garbage collector

    asyncio.run(leave_early())
    asyncio.run(chat.generate(request()))
    asyncio.run(chat.aclose())


@pytest.mark.parametrize("kind", ["openai", "ollama", "ollama-embedding"])
def test_concurrent_calls_in_one_loop_still_work(server: str, kind: str) -> None:
    adapter, call, closer = make(kind, server)

    async def together() -> None:
        await asyncio.gather(*(call(adapter) for _ in range(4)))

    asyncio.run(together())
    asyncio.run(together())
    asyncio.run(closer.aclose())
