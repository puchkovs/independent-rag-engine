"""The embedding queue: serial service, bounded size and wait, honest cancellation, many loops.

The provider under the queue is a double that refuses overlapping calls the way the ONNX embedder
does, so a test fails if the queue ever lets two calls reach it at once.
"""

from __future__ import annotations

import asyncio
import contextlib
import threading
import time
from collections.abc import Sequence
from pathlib import Path

import numpy as np
import pytest

from rag_engine import container
from rag_engine.config.settings import EmbeddingSettings
from rag_engine.domain import ErrorCode, RagError
from rag_engine.embedding.bounded import BoundedEmbedder
from rag_engine.ports import Vectors
from rag_engine.system import SystemClock
from rag_engine.testing import HashingEmbedder

pytestmark = pytest.mark.unit


class Gated(HashingEmbedder):
    """Blocks every call on its own gate (opened by ``open``) and refuses an overlapping call."""

    def __init__(self) -> None:
        super().__init__(dimension=16)
        self.active = 0
        self.started: list[str] = []
        self._gates: dict[str, tuple[asyncio.AbstractEventLoop, asyncio.Event]] = {}
        self._open: set[str] = set()
        self.fail_on: set[str] = set()

    def open(self, text: str) -> None:
        self._open.add(text)
        if text in self._gates:
            loop, gate = self._gates[text]
            with contextlib.suppress(RuntimeError):  # its loop has already ended
                loop.call_soon_threadsafe(gate.set)  # callable from any thread

    async def embed_documents(self, texts: Sequence[str]) -> Vectors:
        return await self.embed_query(texts[0])

    async def embed_query(self, text: str) -> Vectors:
        if self.active:
            raise RagError(ErrorCode.E_RESOURCE_GATE, "previous inference is still running")
        self.active += 1
        self.started.append(text)
        try:
            gate = asyncio.Event()
            self._gates[text] = (asyncio.get_running_loop(), gate)
            if text in self._open:
                gate.set()
            await gate.wait()
            if text in self.fail_on:
                raise RagError(ErrorCode.E_PROVIDER_UNAVAILABLE, "boom")
            return await super().embed_documents([text])
        finally:
            self.active -= 1


def queue(inner: Gated, waiting: int = 4, wait_s: float = 5.0) -> BoundedEmbedder:
    return BoundedEmbedder(inner, max_waiting=waiting, max_wait_s=wait_s)


async def settle() -> None:
    for _ in range(30):
        await asyncio.sleep(0)


def test_calls_are_served_one_at_a_time_in_arrival_order() -> None:
    async def scenario() -> None:
        inner = Gated()
        bounded = queue(inner)
        tasks = [asyncio.create_task(bounded.embed_query(name)) for name in ("a", "b", "c", "d")]
        await settle()
        assert inner.started == ["a"]  # the others wait; none reaches the provider
        assert bounded.stats().waiting == 3
        for name in ("a", "b", "c", "d"):
            inner.open(name)
            await settle()
        results = await asyncio.gather(*tasks)
        assert [r.shape for r in results] == [(1, 16)] * 4
        assert inner.started == ["a", "b", "c", "d"]
        assert bounded.stats().served == 4
        assert bounded.stats().waiting == 0 and not bounded.stats().running

    asyncio.run(scenario())


def test_a_full_queue_refuses_the_next_call_at_once_and_the_others_still_finish() -> None:
    async def scenario() -> None:
        inner = Gated()
        bounded = queue(inner, waiting=2)
        tasks = [asyncio.create_task(bounded.embed_query(n)) for n in ("a", "b", "c")]
        await settle()
        with pytest.raises(RagError) as refused:
            await bounded.embed_query("d")
        error = refused.value
        assert error.code is ErrorCode.E_RESOURCE_GATE and error.retryable
        assert error.context["reason"] == "queue_full" and error.context["limit"] == 2
        for name in ("a", "b", "c"):
            inner.open(name)
        await asyncio.gather(*tasks)
        assert bounded.stats().refused_full == 1 and bounded.stats().served == 3

    asyncio.run(scenario())


def test_no_waiting_room_means_an_overlapping_call_is_refused_not_lost() -> None:
    async def scenario() -> None:
        inner = Gated()
        bounded = queue(inner, waiting=0)
        first = asyncio.create_task(bounded.embed_query("a"))
        await settle()
        with pytest.raises(RagError) as refused:
            await bounded.embed_query("b")
        assert refused.value.context["reason"] == "queue_full"
        inner.open("a")
        await first
        inner.open("c")
        assert (await bounded.embed_query("c")).shape == (1, 16)  # free again afterwards

    asyncio.run(scenario())


def test_a_call_that_waits_too_long_is_refused_and_leaves_the_queue() -> None:
    async def scenario() -> None:
        inner = Gated()
        bounded = queue(inner, wait_s=0.05)
        running = asyncio.create_task(bounded.embed_query("a"))
        await settle()
        with pytest.raises(RagError) as refused:
            await bounded.embed_query("b")
        assert refused.value.retryable and refused.value.context["reason"] == "queue_timeout"
        assert bounded.stats().waiting == 0 and bounded.stats().refused_timeout == 1
        inner.open("a")
        await running
        inner.open("c")
        await bounded.embed_query("c")  # the abandoned turn did not block anyone
        assert inner.started == ["a", "c"]

    asyncio.run(scenario())


def test_cancelling_a_waiting_call_frees_its_place_without_touching_the_others() -> None:
    async def scenario() -> None:
        inner = Gated()
        bounded = queue(inner)
        running = asyncio.create_task(bounded.embed_query("a"))
        doomed = asyncio.create_task(bounded.embed_query("b"))
        patient = asyncio.create_task(bounded.embed_query("c"))
        await settle()
        doomed.cancel()
        with pytest.raises(asyncio.CancelledError):
            await doomed
        assert bounded.stats().waiting == 1
        inner.open("a")
        inner.open("c")
        await asyncio.gather(running, patient)
        assert inner.started == ["a", "c"]

    asyncio.run(scenario())


def test_a_cancelled_running_call_keeps_the_turn_until_the_inference_ends() -> None:
    async def scenario() -> None:
        inner = Gated()
        bounded = queue(inner)
        running = asyncio.create_task(bounded.embed_query("a"))
        waiting = asyncio.create_task(bounded.embed_query("b"))
        await settle()
        running.cancel()
        with pytest.raises(asyncio.CancelledError):
            await running
        await settle()
        assert inner.started == ["a"] and bounded.stats().running  # "b" must not overlap "a"
        inner.open("a")
        await settle()
        assert inner.started == ["a", "b"]
        inner.open("b")
        assert (await waiting).shape == (1, 16)

    asyncio.run(scenario())


def test_a_failing_call_hands_the_turn_on_and_its_error_reaches_only_its_caller() -> None:
    async def scenario() -> None:
        inner = Gated()
        inner.fail_on.add("a")
        bounded = queue(inner)
        first = asyncio.create_task(bounded.embed_query("a"))
        second = asyncio.create_task(bounded.embed_query("b"))
        await settle()
        inner.open("a")
        with pytest.raises(RagError) as failed:
            await first
        assert failed.value.code is ErrorCode.E_PROVIDER_UNAVAILABLE
        inner.open("b")
        assert (await second).shape == (1, 16)
        assert bounded.stats().served == 1

    asyncio.run(scenario())


def test_documents_and_queries_share_one_line() -> None:
    async def scenario() -> None:
        inner = Gated()
        bounded = queue(inner)
        docs = asyncio.create_task(bounded.embed_documents(["doc"]))
        query = asyncio.create_task(bounded.embed_query("q"))
        await settle()
        assert inner.started == ["doc"]
        inner.open("doc")
        inner.open("q")
        await asyncio.gather(docs, query)
        assert inner.started == ["doc", "q"]

    asyncio.run(scenario())


def test_one_queue_serves_callers_in_different_event_loops() -> None:
    inner = Gated()
    bounded = queue(inner)
    other: list[str] = []

    def in_another_loop() -> None:
        async def call() -> None:
            await bounded.embed_query("other")
            other.append("done")

        asyncio.run(call())

    async def scenario() -> None:
        holding = asyncio.create_task(bounded.embed_query("main"))
        await settle()
        worker = threading.Thread(target=in_another_loop)
        worker.start()
        while bounded.stats().waiting == 0:  # the other loop is queued behind the first call
            await asyncio.sleep(0.01)
        inner.open("main")
        await holding
        while not other:
            # the gate belongs to the loop that opened it, so it is the other loop that finishes
            await asyncio.sleep(0.01)
            inner.open("other")
        worker.join(timeout=5)
        assert not worker.is_alive()

    asyncio.run(scenario())
    assert other == ["done"]
    assert inner.started == ["main", "other"] and not bounded.stats().running


@pytest.mark.filterwarnings("ignore::pytest.PytestUnraisableExceptionWarning")
def test_a_waiter_whose_loop_was_closed_is_skipped() -> None:
    inner = Gated()
    bounded = queue(inner)

    def abandon_a_loop_while_queued() -> None:
        lost = asyncio.new_event_loop()
        pending = lost.create_task(bounded.embed_query("lost"))
        lost.run_until_complete(asyncio.sleep(0.05))  # "lost" is now queued on a loop...
        assert not pending.done()
        lost.close()  # ...that goes away without cancelling it

    async def holder() -> None:
        running = asyncio.create_task(bounded.embed_query("main"))
        await settle()
        thread = threading.Thread(target=abandon_a_loop_while_queued)
        thread.start()
        while bounded.stats().waiting == 0:
            await asyncio.sleep(0.01)
        thread.join(timeout=5)
        patient = asyncio.create_task(bounded.embed_query("patient"))
        await settle()
        assert bounded.stats().waiting == 2  # the lost waiter is still in line
        inner.open("main")
        inner.open("patient")
        await running
        assert (await patient).shape == (1, 16)  # the turn skipped the dead loop

    asyncio.run(holder())
    assert inner.started == ["main", "patient"] and not bounded.stats().running


def test_limits_must_be_valid() -> None:
    with pytest.raises(RagError) as bad:
        BoundedEmbedder(Gated(), max_waiting=-1, max_wait_s=1.0)
    assert bad.value.code is ErrorCode.E_CONFIG_INVALID
    with pytest.raises(RagError):
        BoundedEmbedder(Gated(), max_waiting=1, max_wait_s=0)


def test_vectors_pass_through_unchanged() -> None:
    async def scenario() -> None:
        inner = Gated()
        inner.open("x")
        bounded = queue(inner)
        direct = await HashingEmbedder(dimension=16).embed_documents(["x"])
        queued = await bounded.embed_query("x")
        assert np.array_equal(direct, queued)
        assert bounded.model_id == inner.model_id and bounded.dimension == 16

    asyncio.run(scenario())


def test_a_provider_that_fails_before_it_starts_does_not_keep_the_turn() -> None:
    class Broken(Gated):
        def embed_query(self, text: str) -> Vectors:  # type: ignore[override]
            raise RuntimeError("raised before any coroutine existed")

    async def scenario() -> None:
        bounded = queue(Broken())
        with pytest.raises(RuntimeError):
            await bounded.embed_query("a")
        assert not bounded.stats().running and bounded.stats().waiting == 0
        with pytest.raises(RuntimeError):  # and the next caller is not stuck behind a ghost
            await asyncio.wait_for(bounded.embed_query("b"), timeout=1)

    asyncio.run(scenario())


def embedding_settings(provider: str, **extra: object) -> EmbeddingSettings:
    return EmbeddingSettings(
        enabled=True,
        provider=provider,
        model="m",
        revision="r1",
        dimension=16,
        **extra,
    )


def test_the_container_queues_the_in_process_model_with_the_configured_bounds(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    class FakeOnnx(HashingEmbedder):
        def __init__(self, model: object, model_dir: Path) -> None:
            super().__init__(dimension=16)

        def close(self) -> None:
            pass

    monkeypatch.setattr(container, "OnnxEmbedder", FakeOnnx)
    monkeypatch.setattr(container, "trim_heap", lambda: True)
    settings = embedding_settings(
        "onnx", model_dir=tmp_path, queue_max_waiting=3, queue_max_wait_s=2.5
    )
    built = container.build_embedding(settings, SystemClock())
    assert isinstance(built.serving, BoundedEmbedder) and isinstance(built.provider, FakeOnnx)
    assert (built.serving._max_waiting, built.serving._max_wait_s) == (3, 2.5)
    asyncio.run(built.aclose())


def test_a_provider_that_serves_requests_concurrently_is_not_queued() -> None:
    built = container.build_embedding(embedding_settings("ollama"), SystemClock())
    assert built.serving is built.provider
    asyncio.run(built.aclose())


def test_a_model_still_busy_with_an_abandoned_call_is_refused_never_called_twice() -> None:
    class Busy(Gated):
        busy = True

        async def wait_idle(self, timeout_s: float) -> bool:
            if self.busy:
                await asyncio.sleep(min(timeout_s, 0.01))
                return False
            return True

    async def scenario() -> None:
        inner = Busy()
        bounded = BoundedEmbedder(inner, max_waiting=2, max_wait_s=5.0, idle_wait_s=0.05)
        with pytest.raises(RagError) as refused:
            await bounded.embed_query("a")
        error = refused.value
        assert error.code is ErrorCode.E_RESOURCE_GATE and error.retryable
        assert error.context["reason"] == "model_busy"
        assert inner.started == [] and inner.active == 0  # the provider was never reached
        assert bounded.stats().refused_busy == 1 and not bounded.stats().running  # the turn is free
        inner.busy = False
        inner.open("b")
        assert (await bounded.embed_query("b")).shape == (1, 16)

    asyncio.run(scenario())


def test_a_refused_call_is_held_for_at_most_the_two_waits_together() -> None:
    """``queue_max_wait_s`` and ``queue_idle_wait_s`` add up (the first for a turn, the second once
    the turn is held and the model is still busy); the documented bound is their sum."""

    class Stuck(Gated):
        stuck = False

        async def wait_idle(self, timeout_s: float) -> bool:
            if not self.stuck:
                return True
            await asyncio.sleep(timeout_s)  # never returns early
            return False

    async def timed(call: asyncio.Future[object] | object) -> tuple[float, RagError]:
        began = time.monotonic()
        with pytest.raises(RagError) as refused:
            await call  # type: ignore[misc]
        return time.monotonic() - began, refused.value

    async def scenario() -> None:
        inner = Stuck()
        bounded = BoundedEmbedder(inner, max_waiting=2, max_wait_s=0.3, idle_wait_s=0.3)
        holder = asyncio.create_task(bounded.embed_query("h"))
        await settle()
        # (1) a turn that never comes: refused by the queue wait alone
        waited, error = await timed(bounded.embed_query("w1"))
        assert error.context["reason"] == "queue_timeout" and 0.3 <= waited < 1.5
        # (2) the turn comes late and the model is still busy: both waits are spent
        inner.stuck = True
        late = asyncio.create_task(timed(bounded.embed_query("w2")))
        await asyncio.sleep(0.2)
        inner.open("h")  # the holder ends, w2 gets its turn after about 0.2 s
        await holder
        total, error = await late
        assert error.context["reason"] == "model_busy"
        assert 0.45 <= total < 2.0  # about 0.2 + 0.3: more than either wait alone, within the sum
        assert inner.started == ["h"]  # the provider was never reached by w1 or w2

    asyncio.run(scenario())
