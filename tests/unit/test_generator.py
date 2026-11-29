"""AnswerGenerator: grounded answers, refusals, retries, truncation and streaming."""

from __future__ import annotations

import asyncio

import pytest

from rag_engine.context.prompt import REFUSAL_SENTINEL
from rag_engine.domain import AnswerStatus, CitationProblem, ErrorCode, RagError
from rag_engine.generation.generator import (
    AnswerEvent,
    AnswerGenerator,
    CitationsEvent,
    DeltaEvent,
    DoneEvent,
    EvidenceEvent,
    GenerationPolicy,
    RetractEvent,
)
from rag_engine.ports import Delta, FinishReason, ModelLimits
from rag_engine.testing import Fail, Reply, ScriptedLLM
from tests.factories import make_ids
from tests.unit.test_citations import BACKUPS, PRINTERS, make_context

pytestmark = pytest.mark.unit

REQUEST_ID = make_ids().request_id()
GOOD = "Backups run every night at 02:30 UTC [E1]."
CONTEXT = make_context(BACKUPS, PRINTERS)


def generator(
    *steps: Reply | Fail, policy: GenerationPolicy | None = None, **limits: int
) -> tuple[AnswerGenerator, ScriptedLLM]:
    llm = ScriptedLLM(
        list(steps),
        limits=ModelLimits(limits.get("window", 8192), limits.get("max_new", 1024)),
    )
    return AnswerGenerator(llm, policy=policy or GenerationPolicy()), llm


def answer(gen: AnswerGenerator, question: str = "When do backups run?"):  # type: ignore[no-untyped-def]
    return asyncio.run(gen.answer(REQUEST_ID, question, CONTEXT))


def test_a_grounded_answer_carries_resolved_citations_and_accounting() -> None:
    gen, llm = generator(Reply(GOOD))
    result = answer(gen)
    assert result.status is AnswerStatus.ANSWERED and result.text == GOOD
    assert [c.evidence_id for c in result.citations] == ["E1"]
    assert result.citations[0].locator.source_key == "d1.md" and result.citations[0].uses == 1
    assert result.check is not None and result.check.ok and result.attempts == 1
    assert result.usage.prompt_tokens > 0 and result.usage.completion_tokens > 0
    assert len(result.prompt_sha256) == 64 and result.template_id == "answer.v1"
    request = llm.calls[0]
    assert request.params.temperature == 0.0 and "Question: When do backups run?" in request.prompt


def test_the_sentinel_is_a_refusal_without_citations() -> None:
    gen, _ = generator(Reply(f"  {REFUSAL_SENTINEL}\n"))
    result = answer(gen)
    assert result.status is AnswerStatus.REFUSED and result.text == "" and not result.citations


def test_an_empty_context_refuses_without_calling_the_model() -> None:
    gen, llm = generator()
    result = asyncio.run(gen.answer(REQUEST_ID, "Q?", make_context()))
    assert result.status is AnswerStatus.REFUSED and "no_evidence" in result.warnings
    assert llm.calls == ()


def test_an_empty_reply_is_retried_once_with_a_warmer_temperature() -> None:
    gen, llm = generator(Reply("   "), Reply(GOOD))
    result = answer(gen)
    assert result.attempts == 2 and result.status is AnswerStatus.ANSWERED
    assert [c.params.temperature for c in llm.calls] == [0.0, 0.3]
    assert result.usage.completion_tokens >= 7  # usage is summed over attempts


def test_a_reply_cut_off_before_any_text_is_retried_with_a_larger_allowance() -> None:
    # a reasoning model spends the allowance on hidden thought and returns nothing visible
    gen, llm = generator(
        Reply("", FinishReason.LENGTH), Reply(GOOD), policy=GenerationPolicy(max_new_tokens=200)
    )
    result = answer(gen)
    assert result.status is AnswerStatus.ANSWERED and result.attempts == 2
    first, second = (c.params.max_new_tokens for c in llm.calls)
    assert second == 2 * first
    assert "answer_budget_raised" in result.warnings


def test_the_larger_allowance_never_passes_the_models_own_cap() -> None:
    gen, llm = generator(
        Reply("", FinishReason.LENGTH),
        Reply(GOOD),
        policy=GenerationPolicy(max_new_tokens=700),
        max_new=900,
    )
    answer(gen)
    first, second = (c.params.max_new_tokens for c in llm.calls)
    assert (first, second) == (700, 900)


def test_an_empty_reply_that_ended_normally_keeps_the_allowance() -> None:
    gen, llm = generator(Reply("   "), Reply(GOOD))
    result = answer(gen)
    first, second = (c.params.max_new_tokens for c in llm.calls)
    assert first == second and "answer_budget_raised" not in result.warnings


def test_a_degenerate_answer_twice_is_an_error() -> None:
    gen, _ = generator(Reply(""), Reply("the the the the the the the the the the the the the"))
    with pytest.raises(RagError) as info:
        answer(gen)
    assert info.value.code is ErrorCode.E_DEGENERATE_ANSWER


def test_a_sentinel_mixed_with_prose_is_degenerate() -> None:
    gen, _ = generator(Reply(f"{REFUSAL_SENTINEL} but backups run nightly [E1]."), Reply(GOOD))
    assert answer(gen).attempts == 2


def test_an_invented_marker_is_retried_and_then_fails_loudly() -> None:
    gen, _ = generator(Reply("Backups run nightly [E5]."), Reply("Backups run nightly [E9]."))
    with pytest.raises(RagError) as info:
        answer(gen)
    assert info.value.code is ErrorCode.E_CITATION_INVALID
    assert info.value.context["problems"] == ("unknown_marker", "no_citation")
    assert info.value.context["unknown"] == ("E9",)


def test_a_missing_citation_is_repaired_by_the_retry() -> None:
    gen, _ = generator(Reply("Backups run every night."), Reply(GOOD))
    result = answer(gen)
    assert result.attempts == 2 and [c.evidence_id for c in result.citations] == ["E1"]


def test_a_low_overlap_sentence_is_reported_not_fatal_by_default() -> None:
    text = "The printers are encrypted with a hardware token [E1]."
    result = answer(generator(Reply(text))[0])
    assert result.status is AnswerStatus.ANSWERED
    assert result.check is not None and CitationProblem.LOW_OVERLAP in result.check.problems


def test_strict_overlap_treats_an_ungrounded_sentence_as_invalid() -> None:
    text = "The printers are encrypted with a hardware token [E1]."
    gen, _ = generator(Reply(text), Reply(text), policy=GenerationPolicy(strict_overlap=True))
    with pytest.raises(RagError) as info:
        answer(gen)
    assert info.value.code is ErrorCode.E_CITATION_INVALID


def test_a_prompt_that_cannot_fit_the_window_is_refused_before_the_call() -> None:
    gen, llm = generator(Reply(GOOD), window=60, max_new=20)
    with pytest.raises(RagError) as info:
        answer(gen)
    assert info.value.code is ErrorCode.E_CONTEXT_BUDGET and llm.calls == ()


def test_a_silently_truncated_prompt_is_detected_from_the_reported_tokens() -> None:
    gen, _ = generator(Reply(GOOD, prompt_tokens=8191), window=8192, max_new=512)
    with pytest.raises(RagError) as info:
        answer(gen)
    assert info.value.code is ErrorCode.E_CONTEXT_TRUNCATED


def test_a_large_gap_between_counted_and_reported_tokens_is_a_warning() -> None:
    gen, llm = generator(Reply(GOOD))
    counted = llm.count_tokens(CONTEXT.evidence[0].text) * 40
    gen, _ = generator(Reply(GOOD, prompt_tokens=counted))
    assert "token_count_drift" in answer(gen).warnings


def test_an_answer_cut_by_the_length_limit_is_flagged() -> None:
    gen, _ = generator(Reply(GOOD, finish_reason=FinishReason.LENGTH))
    result = answer(gen)
    assert "answer_truncated" in result.warnings and result.status is AnswerStatus.ANSWERED


def test_provider_errors_propagate_unchanged() -> None:
    error = RagError(ErrorCode.E_PROVIDER_UNAVAILABLE, "down")
    gen, _ = generator(Fail(error))
    with pytest.raises(RagError) as info:
        answer(gen)
    assert info.value is error


# --------------------------------------------------------------------------- streaming


async def collect(gen: AnswerGenerator, *, verified_only: bool = False) -> list[AnswerEvent]:
    return [
        e
        async for e in gen.stream(
            REQUEST_ID, "When do backups run?", CONTEXT, verified_only=verified_only
        )
    ]


async def collect_until_error(
    gen: AnswerGenerator, *, verified_only: bool = False
) -> tuple[list[AnswerEvent], RagError]:
    seen: list[AnswerEvent] = []
    try:
        async for event in gen.stream(
            REQUEST_ID, "When do backups run?", CONTEXT, verified_only=verified_only
        ):
            seen.append(event)
    except RagError as error:
        return seen, error
    raise AssertionError("the stream was expected to fail")


def test_a_stream_orders_evidence_deltas_citations_and_done() -> None:
    events = asyncio.run(collect(generator(Reply(GOOD))[0]))
    kinds = [type(e) for e in events]
    assert kinds[0] is EvidenceEvent and kinds[-1] is DoneEvent and kinds[-2] is CitationsEvent
    assert all(k is DeltaEvent for k in kinds[1:-2]) and len(kinds) > 4
    assert len(events[0].evidence) == 2  # type: ignore[union-attr]


def test_live_deltas_are_marked_provisional() -> None:
    events = asyncio.run(collect(generator(Reply(GOOD))[0]))
    deltas = [e for e in events if isinstance(e, DeltaEvent)]
    assert deltas and all(d.provisional for d in deltas)


def test_the_stream_equals_the_non_streamed_answer() -> None:
    events = asyncio.run(collect(generator(Reply(GOOD))[0]))
    streamed = "".join(e.text for e in events if isinstance(e, DeltaEvent))
    done = events[-1]
    assert isinstance(done, DoneEvent)
    plain = answer(generator(Reply(GOOD))[0])
    assert streamed == plain.text == done.answer.text
    assert done.answer.citations == plain.citations and "usage_estimated" in done.answer.warnings


def test_a_refusal_streams_no_text() -> None:
    events = asyncio.run(collect(generator(Reply(REFUSAL_SENTINEL))[0]))
    assert not any(isinstance(e, DeltaEvent) for e in events)
    done = events[-1]
    assert isinstance(done, DoneEvent) and done.answer.status is AnswerStatus.REFUSED


def test_a_live_stream_retracts_text_that_failed_validation_before_raising() -> None:
    gen, _ = generator(Reply("Backups run nightly [E5]."))
    seen, error = asyncio.run(collect_until_error(gen))
    assert error.code is ErrorCode.E_CITATION_INVALID
    assert any(isinstance(e, DeltaEvent) for e in seen)  # the draft did reach the client ...
    assert isinstance(seen[-1], RetractEvent)  # ... and was withdrawn before the error
    assert seen[-1].code is ErrorCode.E_CITATION_INVALID
    assert not any(isinstance(e, DoneEvent | CitationsEvent) for e in seen)


def test_a_provider_failure_after_text_was_sent_also_retracts() -> None:
    class Dies(ScriptedLLM):
        async def stream(self, request):  # type: ignore[no-untyped-def]
            yield Delta("Backups run ")
            raise RagError(ErrorCode.E_PROVIDER_UNAVAILABLE, "gone")

    gen = AnswerGenerator(Dies([]))
    seen, error = asyncio.run(collect_until_error(gen))
    assert error.code is ErrorCode.E_PROVIDER_UNAVAILABLE and isinstance(seen[-1], RetractEvent)


def test_verified_only_never_sends_unvalidated_text() -> None:
    gen, _ = generator(Reply("Backups run nightly [E5]."))
    seen, error = asyncio.run(collect_until_error(gen, verified_only=True))
    assert error.code is ErrorCode.E_CITATION_INVALID
    assert [type(e) for e in seen] == [EvidenceEvent]  # nothing but the evidence list


def test_verified_only_sends_the_validated_text_once_as_final() -> None:
    events = asyncio.run(collect(generator(Reply(GOOD))[0], verified_only=True))
    deltas = [e for e in events if isinstance(e, DeltaEvent)]
    assert len(deltas) == 1 and not deltas[0].provisional and deltas[0].text == GOOD
    assert isinstance(events[-1], DoneEvent) and events[-1].answer.text == GOOD


# ------------------------------------------------------------ acceptance scenarios (P7.5, P7.6)


@pytest.mark.parametrize("window", [1024, 2048, 4096, 8192])
@pytest.mark.parametrize("gap", [0, 1])
def test_a_prompt_cut_to_the_window_is_always_caught(window: int, gap: int) -> None:
    gen, _ = generator(Reply(GOOD, prompt_tokens=window - gap), window=window, max_new=256)
    with pytest.raises(RagError) as info:
        answer(gen)
    assert info.value.code is ErrorCode.E_CONTEXT_TRUNCATED


@pytest.mark.parametrize(
    "reply",
    [
        Reply("x"),
        Reply(""),
        Reply(" \n"),
        Reply("?"),
        Reply("[E1]"),
        Reply("-", finish_reason=FinishReason.LENGTH),
        Reply("", finish_reason=FinishReason.LENGTH),
    ],
)
def test_no_answer_shorter_than_the_threshold_is_ever_returned(reply: Reply) -> None:
    gen, _ = generator(reply, reply)
    with pytest.raises(RagError) as info:
        answer(gen)
    assert info.value.code is ErrorCode.E_DEGENERATE_ANSWER


def test_the_default_threshold_is_the_specified_twenty_characters_without_markers() -> None:
    short = "Nightly at 02:30 [E1]."  # 15 characters once the marker is removed
    gen, _ = generator(Reply(short), Reply(short))
    with pytest.raises(RagError) as info:
        answer(gen)
    assert info.value.code is ErrorCode.E_DEGENERATE_ANSWER
    long = "Backups run every night [E1]."  # 24 characters
    assert answer(generator(Reply(long))[0]).status is AnswerStatus.ANSWERED


def test_the_threshold_is_configurable_and_a_short_answer_passes_when_allowed() -> None:
    gen, _ = generator(Reply("No [E1]."), policy=GenerationPolicy(min_answer_chars=2))
    assert answer(gen).status is AnswerStatus.ANSWERED
    gen, _ = generator(
        Reply("No [E1]."), Reply("No [E1]."), policy=GenerationPolicy(min_answer_chars=5)
    )
    with pytest.raises(RagError):
        answer(gen)


@pytest.mark.parametrize("text", [GOOD, "Backups [E1]\n\nrun every night [E1]", " lead " + GOOD])
def test_stream_and_non_stream_agree_for_any_scripted_text(text: str) -> None:
    plain = answer(generator(Reply(text))[0])
    events = asyncio.run(collect(generator(Reply(text))[0]))
    streamed = "".join(e.text for e in events if isinstance(e, DeltaEvent))
    done = events[-1]
    assert isinstance(done, DoneEvent)
    assert done.answer.text == plain.text == streamed.strip()
    assert done.answer.citations == plain.citations and done.answer.status == plain.status


# ------------------------------------------------------------------ unverified outcome


def lenient() -> GenerationPolicy:
    return GenerationPolicy(unverified_on_invalid=True)


def test_invalid_citations_can_end_as_unverified_with_the_text_kept_apart() -> None:
    bad = "Backups run nightly [E5]."
    gen, _ = generator(Reply(bad), Reply(bad), policy=lenient())
    result = answer(gen)
    assert result.status is AnswerStatus.UNVERIFIED
    assert result.text == "" and not result.citations and result.raw_text == bad
    assert result.check is not None and "E5" in result.check.unknown and result.attempts == 2


def test_a_degenerate_reply_is_still_an_error_when_unverified_is_allowed() -> None:
    gen, _ = generator(Reply(""), Reply(""), policy=lenient())
    with pytest.raises(RagError) as info:
        answer(gen)
    assert info.value.code is ErrorCode.E_DEGENERATE_ANSWER


def test_a_live_stream_retracts_and_then_reports_unverified() -> None:
    gen, _ = generator(Reply("Backups run nightly [E5]."), policy=lenient())
    events = asyncio.run(collect(gen))
    assert any(isinstance(e, RetractEvent) for e in events)
    done = events[-1]
    assert isinstance(done, DoneEvent) and done.answer.status is AnswerStatus.UNVERIFIED
    assert [type(e) for e in events[-3:]] == [RetractEvent, CitationsEvent, DoneEvent]


def test_a_verified_stream_reports_unverified_without_sending_any_text() -> None:
    gen, _ = generator(Reply("Backups run nightly [E5]."), policy=lenient())
    events = asyncio.run(collect(gen, verified_only=True))
    assert not any(isinstance(e, DeltaEvent | RetractEvent) for e in events)
    done = events[-1]
    assert isinstance(done, DoneEvent) and done.answer.status is AnswerStatus.UNVERIFIED


def test_the_generator_reports_the_limits_of_its_model() -> None:
    gen, _ = generator(window=4096, max_new=128)
    assert gen.limits() == ModelLimits(4096, 128)


# ------------------------------------------------------------------ accounting on failure


def test_a_failure_reports_the_attempts_and_the_tokens_that_were_spent() -> None:
    gen, _ = generator(Reply(""), Reply("the the the the the the the the the the the the the"))
    with pytest.raises(RagError) as info:
        answer(gen)
    context = info.value.context
    assert context["llm_attempts"] == 2
    assert isinstance(context["prompt_tokens"], int) and context["prompt_tokens"] > 0
    assert isinstance(context["completion_tokens"], int) and context["completion_tokens"] > 0


def test_a_provider_failure_on_the_first_call_still_counts_the_attempt() -> None:
    down = RagError(ErrorCode.E_RATE_LIMITED, "slow down")
    gen, _ = generator(Fail(down))
    with pytest.raises(RagError) as info:
        answer(gen)
    assert info.value.code is ErrorCode.E_RATE_LIMITED
    assert info.value.context["llm_attempts"] == 1 and info.value.context["prompt_tokens"] == 0


def test_a_provider_failure_on_the_retry_keeps_what_the_first_attempt_cost() -> None:
    gen, _ = generator(Reply(""), Fail(RagError(ErrorCode.E_RATE_LIMITED, "slow down")))
    with pytest.raises(RagError) as info:
        answer(gen)
    assert info.value.context["llm_attempts"] == 2
    spent = info.value.context["prompt_tokens"]
    assert isinstance(spent, int) and spent > 0


# -------------------------------------------- terse answers, retry hint, diagnostics (round 3)

TERSE = "14 days [E1]"  # a correct answer of 7 letters, which is under the 20-character floor


def test_a_retried_answer_keeps_the_note_of_every_attempt() -> None:
    gen, _ = generator(Reply(TERSE), Reply(GOOD))
    result = answer(gen)
    assert result.attempts == 2
    assert result.warnings[0].startswith("attempt1:finish=stop,chars=12,out=")
    assert "problem=E_DEGENERATE_ANSWER" in result.warnings[0]
    assert result.warnings[1].startswith("attempt2:") and "problem" not in result.warnings[1]


def test_a_single_good_attempt_adds_no_note() -> None:
    gen, _ = generator(Reply(GOOD))
    assert not any(w.startswith("attempt") for w in answer(gen).warnings)


def test_a_too_short_reply_names_its_reason_and_the_retry_asks_for_a_full_sentence() -> None:
    gen, llm = generator(Reply(TERSE), Reply(GOOD))
    result = answer(gen)
    assert "reason=short" in result.warnings[0] and "plain=7" in result.warnings[0]
    first, second = llm.calls
    assert "complete sentence" not in first.prompt  # the first request is the pinned prompt
    assert "complete sentence" in second.prompt and second.prompt.startswith(first.prompt)


def test_the_hint_is_only_for_a_reply_that_was_too_short() -> None:
    gen, llm = generator(Reply("Backups run nightly [E9]."), Reply(GOOD))
    answer(gen)
    assert "complete sentence" not in llm.calls[1].prompt


def test_the_floor_is_not_lowered_a_terse_reply_twice_is_still_degenerate() -> None:
    gen, _ = generator(Reply(TERSE), Reply(TERSE))
    with pytest.raises(RagError) as info:
        answer(gen)
    assert info.value.code is ErrorCode.E_DEGENERATE_ANSWER
    notes = info.value.context["attempt_notes"]
    assert isinstance(notes, tuple) and all("reason=short" in n for n in notes)


def test_a_rejected_reply_is_kept_in_the_notes_only_when_asked() -> None:
    gen, _ = generator(Reply(TERSE), Reply(GOOD))
    assert not any("text=" in w for w in answer(gen).warnings)
    keep, _ = generator(Reply(TERSE), Reply(GOOD), policy=GenerationPolicy(keep_rejected_text=True))
    assert "text='14 days [E1]'" in answer(keep).warnings[0]
    long = "x" * 400
    keep, _ = generator(Reply(long), Reply(GOOD), policy=GenerationPolicy(keep_rejected_text=True))
    note = answer(keep).warnings[0]
    assert "text='" in note and len(note) < 400  # bounded
