"""Timeouts, bounded retries, a circuit breaker and serialised access around any ``LLMProvider``.

A rate limit (HTTP 429) is waited out, within limits: the provider's own ``Retry-After`` is the
floor of the wait (jitter only lengthens it), a plain failure backs off exponentially with
decorrelating jitter, and no wait is taken that exceeds ``max_wait_s`` or the caller's deadline
(``deadline_scope``): the error then says when to come back (``retry_after_s``) instead of
sleeping into a timeout. Retries stay bounded by ``max_retries``; waiting is cancellable.

Only failures that say "try again" are retried: an error that is flagged ``retryable`` and is
either "the server is unreachable or answers 5xx" (``E_PROVIDER_UNAVAILABLE``) or "slow down"
(``E_RATE_LIMITED``). A 4xx rejection (unknown model, bad request) is neither retried nor counted
against the breaker. A timeout is not retried,
because the deadline already spent the caller's patience and a second try would double it. After
``breaker_failures`` consecutive failed calls the breaker opens and calls fail at once for
``breaker_reset_s`` seconds; the first call after that is a trial that closes or reopens it. A
cancelled call propagates its cancellation, frees its slot and counts as neither success nor
failure. A local model serves one request at a time on this hardware, so calls are serialised
unless the policy allows more.
"""

from __future__ import annotations

import asyncio
import random
import time
from collections.abc import AsyncIterator, Awaitable, Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass

from rag_engine.domain import ErrorCode, RagError, require
from rag_engine.observability import get_logger
from rag_engine.ports import (
    Delta,
    GenerationRequest,
    GenerationResult,
    LLMProvider,
    ModelLimits,
)

_log = get_logger("rag_engine.generation.resilience")
_RETRYABLE = frozenset({ErrorCode.E_PROVIDER_UNAVAILABLE, ErrorCode.E_RATE_LIMITED})
_BREAKING = frozenset({ErrorCode.E_PROVIDER_UNAVAILABLE, ErrorCode.E_PROVIDER_TIMEOUT})


_DEADLINE: ContextVar[float | None] = ContextVar("rag_llm_deadline", default=None)


@contextmanager
def deadline_scope(at: float) -> Iterator[None]:
    """Tell the model calls made inside that the caller gives up at ``at`` (``time.monotonic``)."""
    token = _DEADLINE.set(at)
    try:
        yield
    finally:
        _DEADLINE.reset(token)


def _transient(error: RagError) -> bool:
    if error.code is ErrorCode.E_PROVIDER_TIMEOUT:
        # Only a connection that was never made is repeated: nothing was sent, so nothing is billed
        # twice. A read timeout may have been served, and the deadline already spent the patience.
        return error.retryable and error.context.get("phase") == "connect"
    return error.retryable and error.code in _RETRYABLE


@dataclass(slots=True)
class LlmStats:
    """What the calls to the provider cost, counted where they are made (retries included)."""

    provider_calls: int = 0
    retries: int = 0
    rate_limited: int = 0
    connect_timeouts: int = 0
    waited_s: float = 0.0


@dataclass(frozen=True, slots=True)
class ResiliencePolicy:
    timeout_s: float = 120.0
    max_retries: int = 2
    backoff_s: float = 0.5
    backoff_factor: float = 2.0
    breaker_failures: int = 3
    breaker_reset_s: float = 60.0
    concurrency: int = 1
    max_wait_s: float = 30.0
    """The longest single wait taken before a retry; a longer ask is reported, not slept."""
    jitter: float = 0.25
    """Spread of the waits: a backoff is shortened by up to this share, a provider's own
    ``Retry-After`` is lengthened by up to this share (never cut)."""

    def __post_init__(self) -> None:
        require(
            self.timeout_s > 0
            and self.max_retries >= 0
            and self.backoff_s >= 0
            and self.backoff_factor >= 1.0
            and self.breaker_failures >= 1
            and self.breaker_reset_s > 0
            and self.concurrency >= 1
            and self.max_wait_s >= 0
            and 0.0 <= self.jitter <= 1.0,
            "invalid resilience policy",
        )


class ResilientLLM:
    def __init__(
        self,
        inner: LLMProvider,
        policy: ResiliencePolicy | None = None,
        *,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        monotonic: Callable[[], float] = time.monotonic,
        rng: Callable[[], float] = random.random,
    ) -> None:
        self._inner = inner
        self._policy = policy or ResiliencePolicy()
        self._sleep = sleep
        self._monotonic = monotonic
        self._rng = rng
        self.stats = LlmStats()
        self._slots = asyncio.Semaphore(self._policy.concurrency)
        self._failures = 0
        self._opened_at: float | None = None

    def limits(self) -> ModelLimits:
        return self._inner.limits()

    def count_tokens(self, text: str) -> int:
        return self._inner.count_tokens(text)

    # ------------------------------------------------------------------ breaker

    def _admit(self) -> None:
        if self._opened_at is None:
            return
        remaining = self._opened_at + self._policy.breaker_reset_s - self._monotonic()
        if remaining > 0:
            raise RagError(
                ErrorCode.E_PROVIDER_UNAVAILABLE,
                "the model provider is failing: circuit open, not calling it",
                context={"retry_after_s": round(remaining, 1)},
            )
        # Half-open: this call is the trial. A failure reopens at once, a success closes.
        self._failures = self._policy.breaker_failures - 1

    def _succeeded(self) -> None:
        self._failures = 0
        self._opened_at = None

    def _failed(self, error: RagError) -> None:
        if error.code not in _BREAKING or not error.retryable:
            return
        self._failures += 1
        if self._failures >= self._policy.breaker_failures:
            self._opened_at = self._monotonic()
            _log.warning("llm.circuit_open", failures=self._failures)

    # --------------------------------------------------------------------- calls

    async def generate(self, request: GenerationRequest) -> GenerationResult:
        async with self._slots:
            self._admit()
            delay = self._policy.backoff_s
            for attempt in range(self._policy.max_retries + 1):
                self.stats.provider_calls += 1
                try:
                    async with asyncio.timeout(self._policy.timeout_s):
                        result = await self._inner.generate(request)
                except TimeoutError:
                    error = self._timeout_error()
                    error.annotate(provider_calls=attempt + 1)
                    self._failed(error)
                    raise error from None
                except RagError as error:
                    error.annotate(provider_calls=attempt + 1)
                    self._observe(error)
                    wait = self._wait(error, delay) if _transient(error) else None
                    if wait is not None and attempt < self._policy.max_retries:
                        _log.warning(
                            "llm.retry", attempt=attempt + 1, code=error.code.value, wait_s=wait
                        )
                        self._retrying(wait)
                        await self._sleep(wait)
                        delay *= self._policy.backoff_factor
                        continue
                    self._failed(error)
                    raise
                self._succeeded()
                return result
        raise AssertionError("unreachable")  # pragma: no cover

    async def stream(self, request: GenerationRequest) -> AsyncIterator[Delta]:
        async with self._slots:
            self._admit()
            delay = self._policy.backoff_s
            attempt = 0
            while True:
                started = False
                self.stats.provider_calls += 1
                iterator = self._inner.stream(request).__aiter__()
                try:
                    while True:
                        try:
                            async with asyncio.timeout(self._policy.timeout_s):
                                delta = await iterator.__anext__()
                        except StopAsyncIteration:
                            self._succeeded()
                            return
                        except TimeoutError:
                            error = self._timeout_error()
                            self._failed(error)
                            raise error from None
                        started = True
                        yield delta
                except RagError as error:
                    error.annotate(provider_calls=attempt + 1)
                    self._observe(error)
                    wait = self._wait(error, delay) if _transient(error) else None
                    if started or wait is None or attempt >= self._policy.max_retries:
                        self._failed(error)
                        raise
                    _log.warning(
                        "llm.retry", attempt=attempt + 1, code=error.code.value, wait_s=wait
                    )
                    self._retrying(wait)
                    await self._sleep(wait)
                    delay *= self._policy.backoff_factor
                    attempt += 1
                finally:
                    aclose = getattr(iterator, "aclose", None)
                    if aclose is not None:
                        await aclose()

    def _observe(self, error: RagError) -> None:
        if error.code is ErrorCode.E_RATE_LIMITED:
            self.stats.rate_limited += 1
        elif error.code is ErrorCode.E_PROVIDER_TIMEOUT and error.context.get("phase") == "connect":
            self.stats.connect_timeouts += 1

    def _retrying(self, wait: float) -> None:
        self.stats.retries += 1
        self.stats.waited_s += wait

    def _wait(self, error: RagError, backoff: float) -> float | None:
        """Seconds to wait before the next try, or ``None`` when waiting is not worth it.

        The provider's ``retry_after_s`` is a floor (jitter only adds to it); without one the
        exponential ``backoff`` is used, shortened by jitter so simultaneous callers spread out.
        A wait over ``max_wait_s`` or past the caller's deadline is refused.
        """
        policy = self._policy
        hint = error.context.get("retry_after_s")
        plain = backoff * (1.0 - policy.jitter * self._rng())
        if isinstance(hint, int | float) and not isinstance(hint, bool) and hint > 0:
            wait = max(float(hint) * (1.0 + policy.jitter * self._rng()), plain)
        else:
            wait = plain
        deadline = _DEADLINE.get()
        if wait > policy.max_wait_s or (
            deadline is not None and self._monotonic() + wait >= deadline
        ):
            return None
        return wait

    def _timeout_error(self) -> RagError:
        return RagError(
            ErrorCode.E_PROVIDER_TIMEOUT,
            "the model provider did not answer in time",
            context={"timeout_s": self._policy.timeout_s},
        )
