"""A bounded queue in front of an embedding provider that can run one inference at a time.

The ONNX embedder refuses a second inference while one is running, so two simultaneous searches
used to get ``503 E_RESOURCE_GATE`` for the second. This wrapper serves the calls one at a time in
arrival order and bounds both sides of the wait:

* **size**: at most ``max_waiting`` calls wait; the next one is refused at once;
* **time**: a call that waited ``max_wait_s`` without a turn is refused;
* **a stuck model**: a turn that finds the model still busy with an abandoned call waits
  ``idle_wait_s`` for it and is then refused (``model_busy``); it never starts a second inference.

Both refusals are the retryable ``E_RESOURCE_GATE`` (HTTP 503) with the reason in the context, so
the public error contract does not change. A caller that is cancelled while it waits leaves the
queue and costs nothing. A caller cancelled while its own inference runs stops waiting at once, but
the inference cannot be interrupted, so it keeps its turn until it ends and the next call starts
only then; the provider never sees two overlapping calls. If the caller's event loop ends before the
inference does, the turn passes on while the thread is still inside the model; a provider that has
``wait_idle()`` (the ONNX adapter) is awaited by the next call before it starts, so the overlap is
still excluded.

The queue uses no event-loop primitive of its own, so one provider can be used from several loops
(the command line runs short-lived loops; a service has one). Waiters are woken through their own
loop, and a loop that has been closed is skipped.
"""

from __future__ import annotations

import asyncio
import threading
from collections import deque
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass

from rag_engine.domain import EmbeddingModelId, ErrorCode, RagError
from rag_engine.ports import EmbeddingProvider
from rag_engine.ports.embedding import Vectors


@dataclass(eq=False, slots=True)
class _Waiter:
    loop: asyncio.AbstractEventLoop
    future: asyncio.Future[None]


@dataclass(frozen=True, slots=True)
class QueueStats:
    waiting: int
    running: bool
    served: int
    refused_full: int
    refused_timeout: int
    refused_busy: int = 0


class BoundedEmbedder:
    """``EmbeddingProvider`` that admits one call at a time and queues a bounded number more."""

    def __init__(
        self,
        inner: EmbeddingProvider,
        *,
        max_waiting: int,
        max_wait_s: float,
        idle_wait_s: float = 30.0,
    ) -> None:
        if max_waiting < 0 or max_wait_s <= 0 or idle_wait_s <= 0:
            raise RagError(ErrorCode.E_CONFIG_INVALID, "embedding queue limits are invalid")
        self._inner = inner
        self._max_waiting = max_waiting
        self._max_wait_s = max_wait_s
        self._idle_wait_s = idle_wait_s
        self._lock = threading.Lock()
        self._busy = False
        self._queue: deque[_Waiter] = deque()
        self._served = 0
        self._refused_full = 0
        self._refused_timeout = 0
        self._refused_busy = 0

    # ------------------------------------------------------------------ the provider port

    @property
    def model_id(self) -> EmbeddingModelId:
        return self._inner.model_id

    @property
    def dimension(self) -> int:
        return self._inner.dimension

    @property
    def max_input_tokens(self) -> int:
        return self._inner.max_input_tokens

    async def embed_documents(self, texts: Sequence[str]) -> Vectors:
        return await self._run(lambda: self._inner.embed_documents(texts))

    async def embed_query(self, text: str) -> Vectors:
        return await self._run(lambda: self._inner.embed_query(text))

    def stats(self) -> QueueStats:
        with self._lock:
            return QueueStats(
                len(self._queue),
                self._busy,
                self._served,
                self._refused_full,
                self._refused_timeout,
                self._refused_busy,
            )

    # ------------------------------------------------------------------------- the queue

    async def _run(self, call: Callable[[], Awaitable[Vectors]]) -> Vectors:
        waiter = self._enter()
        if waiter is not None:
            await self._wait(waiter)
        # The turn belongs to the inference, not to the caller: shielding keeps it held until the
        # provider is really done, even if the caller is cancelled in the meantime.
        task = asyncio.ensure_future(self._serve(call))
        task.add_done_callback(self._finished)
        return await asyncio.shield(task)

    async def _serve(self, call: Callable[[], Awaitable[Vectors]]) -> Vectors:
        # An earlier caller whose loop ended cannot have stopped its inference: let it finish, but
        # only for ``idle_wait_s``. If it has not, refuse; starting a second inference while the
        # first is still inside the model is never an option, so the refusal is the only way out.
        idle: Callable[[float], Awaitable[bool]] | None = getattr(self._inner, "wait_idle", None)
        if idle is not None and not await idle(self._idle_wait_s):
            with self._lock:
                self._refused_busy += 1
            raise RagError(
                ErrorCode.E_RESOURCE_GATE,
                "the embedding model is still busy with an abandoned call; retry shortly",
                retryable=True,
                context={"reason": "model_busy", "waited_s": self._idle_wait_s},
            )
        return await call()

    def _enter(self) -> _Waiter | None:
        with self._lock:
            if not self._busy and not self._queue:
                self._busy = True
                return None
            if len(self._queue) >= self._max_waiting:
                self._refused_full += 1
                waiting = len(self._queue)
                error = RagError(
                    ErrorCode.E_RESOURCE_GATE,
                    "the embedding queue is full; retry shortly",
                    retryable=True,
                    context={
                        "reason": "queue_full",
                        "waiting": waiting,
                        "limit": self._max_waiting,
                    },
                )
            else:
                loop = asyncio.get_running_loop()
                waiter = _Waiter(loop, loop.create_future())
                self._queue.append(waiter)
                return waiter
        raise error

    async def _wait(self, waiter: _Waiter) -> None:
        try:
            await asyncio.wait_for(waiter.future, self._max_wait_s)
        except TimeoutError:
            self._abandon(waiter)
            with self._lock:
                self._refused_timeout += 1
            raise RagError(
                ErrorCode.E_RESOURCE_GATE,
                "waited too long for the embedding model; retry shortly",
                retryable=True,
                context={"reason": "queue_timeout", "waited_s": self._max_wait_s},
            ) from None
        except BaseException:
            self._abandon(waiter)
            raise

    def _abandon(self, waiter: _Waiter) -> None:
        """A waiter gives up: leave the queue, or hand back a turn it was given but will not use."""
        with self._lock:
            try:
                self._queue.remove(waiter)
                return
            except ValueError:
                pass  # it was already taken off the queue: a turn was (or is being) handed to it
        if waiter.future.done() and not waiter.future.cancelled():
            self._release()  # the turn arrived before the waiter gave up
        # otherwise the pending hand-over finds the future cancelled and passes the turn on

    def _grant(self, waiter: _Waiter) -> None:
        """Runs on the waiter's loop: give it the turn, or pass it on if it has gone."""
        if waiter.future.done():
            self._release()
        else:
            waiter.future.set_result(None)

    def _finished(self, task: asyncio.Future[Vectors]) -> None:
        if not task.cancelled() and task.exception() is None:
            with self._lock:
                self._served += 1
        self._release()

    def _release(self) -> None:
        """The running call ended (or its turn was not used): wake the next waiter, if any."""
        while True:
            with self._lock:
                if not self._queue:
                    self._busy = False
                    return
                waiter = self._queue.popleft()
            try:
                waiter.loop.call_soon_threadsafe(self._grant, waiter)
            except RuntimeError:
                continue  # that loop is closed; its waiter will never run
            return
