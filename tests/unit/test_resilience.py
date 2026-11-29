"""ResilientLLM: timeout, bounded retries, circuit breaker, serialisation and cancellation."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Coroutine
from typing import Any

import pytest

from rag_engine.domain import ErrorCode, RagError
from rag_engine.generation.resilience import ResiliencePolicy, ResilientLLM, deadline_scope
from rag_engine.ports import (
    Delta,
    FinishReason,
    GenerationRequest,
    GenerationResult,
    ModelLimits,
    TokenUsage,
)
from tests.factories import make_ids

pytestmark = pytest.mark.unit

REQUEST = GenerationRequest(make_ids().request_id(), "system", "prompt")
DOWN = RagError(ErrorCode.E_PROVIDER_UNAVAILABLE, "down")
OK = GenerationResult("fine", FinishReason.STOP, TokenUsage(2, 1))


class Flaky:
    """An inner provider that fails a set number of times, then succeeds; can also be slow."""

    def __init__(
        self,
        failures: list[RagError] | None = None,
        *,
        delay: float = 0.0,
        stream_fail_after: int | None = None,
    ) -> None:
        self.failures = list(failures or [])
        self.delay = delay
        self.stream_fail_after = stream_fail_after
        self.calls = 0
        self.active = 0
        self.peak = 0

    def limits(self) -> ModelLimits:
        return ModelLimits(4096, 256)

    def count_tokens(self, text: str) -> int:
        return len(text.split())

    async def generate(self, request: GenerationRequest) -> GenerationResult:
        self.calls += 1
        self.active += 1
        self.peak = max(self.peak, self.active)
        try:
            if self.delay:
                await asyncio.sleep(self.delay)
            if self.failures:
                raise self.failures.pop(0)
            return OK
        finally:
            self.active -= 1

    async def stream(self, request: GenerationRequest) -> AsyncIterator[Delta]:
        self.calls += 1
        if self.failures:
            raise self.failures.pop(0)
        for index, piece in enumerate(["a ", "b ", "c"]):
            if self.stream_fail_after == index:
                raise DOWN
            yield Delta(piece)


class Pause:
    """A recording replacement for ``asyncio.sleep``."""

    def __init__(self) -> None:
        self.waits: list[float] = []

    async def __call__(self, seconds: float) -> None:
        self.waits.append(seconds)


class Tick:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def wrap(inner: Flaky, *, rng: float = 0.0, **policy: float) -> tuple[ResilientLLM, Pause, Tick]:
    pause, tick = Pause(), Tick()
    config = ResiliencePolicy(**{"backoff_s": 0.5, "jitter": 0.0, **policy})  # type: ignore[arg-type]
    return ResilientLLM(inner, config, sleep=pause, monotonic=tick, rng=lambda: rng), pause, tick


def run[T](coro: Coroutine[Any, Any, T]) -> T:
    return asyncio.run(coro)


def test_limits_and_counting_pass_through() -> None:
    llm, _, _ = wrap(Flaky())
    assert llm.limits() == ModelLimits(4096, 256) and llm.count_tokens("a b c") == 3


def test_a_transient_failure_is_retried_with_a_growing_backoff() -> None:
    inner = Flaky([DOWN, DOWN])
    llm, pause, _ = wrap(inner)
    assert run(llm.generate(REQUEST)) == OK
    assert inner.calls == 3 and pause.waits == [0.5, 1.0]


def test_retries_are_bounded_and_the_last_error_is_raised() -> None:
    inner = Flaky([DOWN, DOWN, DOWN, DOWN])
    llm, _, _ = wrap(inner, max_retries=2)
    with pytest.raises(RagError) as info:
        run(llm.generate(REQUEST))
    assert info.value is DOWN and inner.calls == 3


def test_a_rate_limit_is_retried_but_a_permanent_error_is_not() -> None:
    limited = RagError(ErrorCode.E_RATE_LIMITED, "slow down")
    inner = Flaky([limited])
    llm, _, _ = wrap(inner)
    assert run(llm.generate(REQUEST)) == OK
    bad = Flaky([RagError(ErrorCode.E_CONFIG_INVALID, "no such model")])
    llm, _, _ = wrap(bad)
    with pytest.raises(RagError):
        run(llm.generate(REQUEST))
    assert bad.calls == 1


def test_a_slow_provider_times_out_with_a_retryable_error_and_is_not_retried() -> None:
    inner = Flaky(delay=5.0)
    llm, _, _ = wrap(inner, timeout_s=0.05)
    with pytest.raises(RagError) as info:
        run(llm.generate(REQUEST))
    assert info.value.code is ErrorCode.E_PROVIDER_TIMEOUT and info.value.retryable
    assert inner.calls == 1


def test_the_breaker_opens_after_consecutive_failures_and_fails_fast() -> None:
    inner = Flaky([DOWN] * 20)
    llm, _, _ = wrap(inner, max_retries=0, breaker_failures=3)
    for _ in range(3):
        with pytest.raises(RagError):
            run(llm.generate(REQUEST))
    before = inner.calls
    with pytest.raises(RagError) as info:
        run(llm.generate(REQUEST))
    assert info.value.code is ErrorCode.E_PROVIDER_UNAVAILABLE and "circuit" in info.value.message
    assert inner.calls == before and info.value.retryable


def test_the_breaker_allows_a_trial_after_the_reset_time_and_closes_on_success() -> None:
    inner = Flaky([DOWN] * 3)
    llm, _, tick = wrap(inner, max_retries=0, breaker_failures=3, breaker_reset_s=60.0)
    for _ in range(3):
        with pytest.raises(RagError):
            run(llm.generate(REQUEST))
    tick.now += 61
    assert run(llm.generate(REQUEST)) == OK  # the trial succeeds
    assert run(llm.generate(REQUEST)) == OK  # and the breaker stays closed


def test_a_failed_trial_reopens_the_breaker() -> None:
    inner = Flaky([DOWN] * 4)
    llm, _, tick = wrap(inner, max_retries=0, breaker_failures=3, breaker_reset_s=60.0)
    for _ in range(3):
        with pytest.raises(RagError):
            run(llm.generate(REQUEST))
    tick.now += 61
    with pytest.raises(RagError) as trial:
        run(llm.generate(REQUEST))
    assert trial.value is DOWN
    calls = inner.calls
    with pytest.raises(RagError) as fast:
        run(llm.generate(REQUEST))
    assert "circuit" in fast.value.message and inner.calls == calls


def test_a_success_resets_the_failure_count() -> None:
    inner = Flaky([DOWN, DOWN])
    llm, _, _ = wrap(inner, max_retries=0, breaker_failures=3)
    for _ in range(2):
        with pytest.raises(RagError):
            run(llm.generate(REQUEST))
    assert run(llm.generate(REQUEST)) == OK
    inner.failures = [DOWN, DOWN]
    for _ in range(2):
        with pytest.raises(RagError):
            run(llm.generate(REQUEST))
    assert run(llm.generate(REQUEST)) == OK  # never three in a row


def test_calls_are_serialised_by_default() -> None:
    inner = Flaky(delay=0.01)
    llm, _, _ = wrap(inner)

    async def both() -> None:
        await asyncio.gather(llm.generate(REQUEST), llm.generate(REQUEST), llm.generate(REQUEST))

    run(both())
    assert inner.peak == 1 and inner.calls == 3


def test_a_cancelled_call_releases_the_slot_and_does_not_trip_the_breaker() -> None:
    inner = Flaky(delay=5.0)
    llm, _, _ = wrap(inner, breaker_failures=1, timeout_s=30.0)

    async def scenario() -> GenerationResult:
        task = asyncio.create_task(llm.generate(REQUEST))
        await asyncio.sleep(0.02)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        inner.delay = 0.0
        return await llm.generate(REQUEST)

    assert run(scenario()) == OK


async def collect(llm: ResilientLLM) -> str:
    return "".join([d.text async for d in llm.stream(REQUEST)])


def test_a_stream_is_retried_before_the_first_delta() -> None:
    inner = Flaky([DOWN])
    llm, _, _ = wrap(inner)
    assert run(collect(llm)) == "a b c" and inner.calls == 2


def test_a_stream_that_fails_midway_is_not_restarted() -> None:
    inner = Flaky(stream_fail_after=2)
    llm, _, _ = wrap(inner)
    with pytest.raises(RagError):
        run(collect(llm))
    assert inner.calls == 1


def test_a_stalled_stream_times_out_between_deltas() -> None:
    class Stalls(Flaky):
        async def stream(self, request: GenerationRequest) -> AsyncIterator[Delta]:
            yield Delta("first ")
            await asyncio.sleep(5.0)
            yield Delta("never")

    llm, _, _ = wrap(Stalls(), timeout_s=0.05)
    with pytest.raises(RagError) as info:
        run(collect(llm))
    assert info.value.code is ErrorCode.E_PROVIDER_TIMEOUT


@pytest.mark.parametrize(
    "change",
    [{"timeout_s": 0.0}, {"max_retries": -1}, {"breaker_failures": 0}, {"concurrency": 0}],
)
def test_an_invalid_policy_is_refused(change: dict[str, float]) -> None:
    with pytest.raises(RagError):
        ResiliencePolicy(**change)  # type: ignore[arg-type]


def test_a_rejection_that_is_not_retryable_is_neither_retried_nor_counted() -> None:
    rejected = RagError(ErrorCode.E_PROVIDER_UNAVAILABLE, "no such model", retryable=False)
    inner = Flaky([rejected] * 10)
    llm, pause, _ = wrap(inner, breaker_failures=2)
    for _ in range(4):
        with pytest.raises(RagError) as info:
            run(llm.generate(REQUEST))
        assert info.value is rejected
    assert inner.calls == 4 and pause.waits == []  # no retries, and the breaker never opened


# ------------------------------------------------------------------ rate limits (429)


def limited(after: float | None = None) -> RagError:
    context = {} if after is None else {"retry_after_s": after}
    return RagError(ErrorCode.E_RATE_LIMITED, "slow down", context=context)


def test_a_rate_limit_waits_at_least_as_long_as_the_provider_asks() -> None:
    inner = Flaky([limited(7.0)])
    llm, pause, _ = wrap(inner)  # the backoff alone would be 0.5 s
    assert run(llm.generate(REQUEST)) == OK
    assert pause.waits == [7.0]


def test_jitter_never_shortens_a_requested_wait_and_only_shortens_a_plain_backoff() -> None:
    hinted = Flaky([limited(8.0)])
    llm, pause, _ = wrap(hinted, jitter=0.5, rng=1.0)
    run(llm.generate(REQUEST))
    assert pause.waits == [12.0]  # 8 s + up to half of it, never less than 8 s
    plain = Flaky([DOWN])
    llm, pause, _ = wrap(plain, jitter=0.5, rng=1.0)
    run(llm.generate(REQUEST))
    assert pause.waits == [0.25]  # a backoff of 0.5 s, decorrelated downwards
    steady = Flaky([DOWN])
    llm, pause, _ = wrap(steady, jitter=0.5, rng=0.0)
    run(llm.generate(REQUEST))
    assert pause.waits == [0.5]


def test_a_wait_longer_than_the_cap_is_not_taken_and_the_error_says_when_to_come_back() -> None:
    inner = Flaky([limited(120.0)])
    llm, pause, _ = wrap(inner, max_wait_s=30.0)
    with pytest.raises(RagError) as info:
        run(llm.generate(REQUEST))
    assert info.value.code is ErrorCode.E_RATE_LIMITED and inner.calls == 1 and pause.waits == []
    assert (
        info.value.context["retry_after_s"] == 120.0 and info.value.context["provider_calls"] == 1
    )


def test_a_wait_that_does_not_fit_the_deadline_is_not_slept() -> None:
    inner = Flaky([limited(5.0)])
    llm, pause, tick = wrap(inner)
    with deadline_scope(tick.now + 3.0), pytest.raises(RagError) as info:
        run(llm.generate(REQUEST))
    assert info.value.code is ErrorCode.E_RATE_LIMITED and pause.waits == [] and inner.calls == 1


def test_a_wait_that_fits_the_deadline_is_taken() -> None:
    inner = Flaky([limited(2.0)])
    llm, pause, tick = wrap(inner)
    with deadline_scope(tick.now + 10.0):
        assert run(llm.generate(REQUEST)) == OK
    assert pause.waits == [2.0]


def test_repeated_rate_limits_stay_within_max_retries() -> None:
    inner = Flaky([limited(1.0)] * 9)
    llm, pause, _ = wrap(inner, max_retries=2)
    with pytest.raises(RagError) as info:
        run(llm.generate(REQUEST))
    assert inner.calls == 3 and pause.waits == [1.0, 1.0]
    assert info.value.context["provider_calls"] == 3


def test_a_stream_rate_limited_before_its_first_delta_honours_the_wait() -> None:
    inner = Flaky([limited(4.0)])
    llm, pause, _ = wrap(inner)

    async def collect() -> str:
        return "".join([d.text async for d in llm.stream(REQUEST)])

    assert run(collect()) == "a b c" and pause.waits == [4.0]


def test_cancelling_during_a_rate_limit_wait_frees_the_slot_and_leaves_no_state() -> None:
    async def scenario() -> None:
        inner = Flaky([limited(30.0)])
        llm = ResilientLLM(inner, ResiliencePolicy(backoff_s=0.5, jitter=0.0))  # the real sleep
        task = asyncio.create_task(llm.generate(REQUEST))
        await asyncio.sleep(0.05)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert await asyncio.wait_for(llm.generate(REQUEST), 2) == OK  # the slot came back

    run(scenario())


# ------------------------------------------------------------- timeouts and statistics (round 3)


def timed_out(phase: str) -> RagError:
    return RagError(
        ErrorCode.E_PROVIDER_TIMEOUT,
        "timed out",
        retryable=phase == "connect",
        context={"phase": phase},
    )


def test_a_connect_timeout_is_retried_because_nothing_was_sent() -> None:
    inner = Flaky([timed_out("connect")])
    llm, pause, _ = wrap(inner)
    assert run(llm.generate(REQUEST)) == OK and inner.calls == 2 and pause.waits == [0.5]


def test_connect_timeouts_stay_within_max_retries() -> None:
    inner = Flaky([timed_out("connect")] * 9)
    llm, _, _ = wrap(inner, max_retries=2)
    with pytest.raises(RagError) as info:
        run(llm.generate(REQUEST))
    assert inner.calls == 3 and info.value.context["provider_calls"] == 3


def test_a_read_timeout_is_not_retried() -> None:
    inner = Flaky([timed_out("read")])
    llm, _, _ = wrap(inner)
    with pytest.raises(RagError):
        run(llm.generate(REQUEST))
    assert inner.calls == 1  # the request may have been served and billed


def test_the_statistics_count_every_call_retry_and_wait() -> None:
    inner = Flaky([limited(2.0), timed_out("connect")])
    llm, _, _ = wrap(inner)
    run(llm.generate(REQUEST))
    stats = llm.stats
    assert (stats.provider_calls, stats.retries, stats.rate_limited) == (3, 2, 1)
    assert stats.connect_timeouts == 1 and stats.waited_s == pytest.approx(2.0 + 1.0)
