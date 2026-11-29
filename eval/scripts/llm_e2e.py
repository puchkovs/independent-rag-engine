# ruff: noqa: E501
"""End-to-end check of the whole pipeline against a real OpenAI-compatible chat provider.

It exercises what the unit tests only simulate: ingestion, retrieval, context assembly, generation,
citation validation, refusal on insufficient evidence, streaming, cancellation and the handling of
provider errors, all through the product's own code. Only the **public synthetic corpus** of the
repository (``eval/corpus``) may be indexed and sent: the script refuses any other directory. It
never prints, logs or stores the key (the environment variable is read by the adapter and nowhere
else) and checks that the key appears in none of its own output.

It talks to a paid or rate-limited service, so it refuses to run without ``--approved``, which says
that the owner agreed to use this provider. A run sends about 30 chat requests, each allowed
``--max-new-tokens`` (default 1024, a cap and not a spend: a reasoning model such as GPT-OSS counts
its hidden thought against it, so a small value ends in empty replies); the report gives the token
totals and one diagnostic line per question so the cost and any failure can be read off.

The whole online part runs in **one** event loop. The report (``--output``, by default
``eval_runs/llm_e2e_report.json``) is rewritten atomically after every case and every question, so a
stop of any kind (an exception, a signal, the memory watchdog) leaves everything finished so far on
disk, with the stopped case marked ``INTERRUPTED``. Cases end as ``PASS``, ``FAIL`` (the product did
the wrong thing), ``BLOCKED`` (a provider rate limit or a refused resource gate stopped the case: it
could not be judged, which is not a pass) or ``INTERRUPTED``. Resident memory, free memory, swap,
descriptors and threads are recorded at every stage.

Rate limits are the owner's: ``--tokens-per-minute`` / ``--requests-per-minute`` /
``--min-interval-s`` space the requests (the cost of one is reserved as the prompt plus
``--max-new-tokens``, conservatively, and settled with the real usage); the product itself waits out
a 429 (``Retry-After``) within ``--max-retry-wait-s`` and ``--max-retries``. After
``--stop-after-blocked`` rate-limited questions in a row the remaining ones are not asked.

A hosted provider says nothing about a local model server: this checks the OpenAI-compatible
adapter and the pipeline, **not** Ollama.

    export GROQ_API_KEY=...        # supplied by the owner; never committed
    uv run python eval/scripts/llm_e2e.py --approved --embed-dir <e5 dir> \\
        --base-url https://api.groq.com/openai/v1 --model <model> --api-key-env GROQ_API_KEY \\
        --output eval_runs/llm_e2e_groq.json
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import signal
import sys
import tempfile
import traceback
from dataclasses import asdict, dataclass, field
from pathlib import Path
from types import FrameType
from typing import Any

import resource_guard
from e2e_report import DurableReport, Outcome, redact
from pacing import Pacer
from retrieval_eval import ROOT, write_config

from rag_engine.cli.main import main as rag
from rag_engine.container import DefaultContainer
from rag_engine.domain import AskStatus, ErrorCode, RetrievalQuery
from rag_engine.evaluation.dataset import load_dataset
from rag_engine.evaluation.judge import LexicalJudge
from rag_engine.evaluation.llm_run import AnswerRecord, evaluate_answers, summarize_records
from rag_engine.pipeline import PipelineAnswer

PUBLIC = ROOT / "eval" / "corpus"
ANSWERABLE, UNANSWERABLE = 8, 6
BLOCKING = {ErrorCode.E_RATE_LIMITED.value, ErrorCode.E_RESOURCE_GATE.value}
"""Error codes that say the case could not be judged (a limit outside the product), not that the
product failed."""
_MARKER_FORMS = {
    "strict": re.compile(r"\[E[1-9][0-9]*\]"),
    "list_in_brackets": re.compile(r"\[E[1-9][0-9]*\s*[,;]\s*E[1-9]"),
    "spaced": re.compile(r"\[E\s+[1-9]"),
    "fullwidth": re.compile(r"[\u3010\uff3b]\s*E[1-9]"),
    "parenthesis": re.compile(r"\(E[1-9][0-9]*\)"),
    "bare": re.compile(r"(?<![\[\w])E[1-9][0-9]*(?![\]\w])"),
}


@dataclass
class Run:
    """What the stages of one run share."""

    args: argparse.Namespace
    report: DurableReport
    pacer: Pacer
    tracker: resource_guard.Tracker
    secret: str
    prompt_estimate: int
    blocked_streak: int = 0
    tokens_spent: int = 0
    tokens_questions: int = 0
    requests: int = 0
    answers: list[PipelineAnswer] = field(default_factory=list)
    provider: dict[str, float] = field(
        default_factory=lambda: {
            "calls": 0,
            "retries": 0,
            "rate_limited": 0,
            "connect_timeouts": 0,
            "waited_s": 0.0,
        }
    )

    def absorb(self, services: Any) -> None:
        """Add what the model calls of a finished scope cost (calls, retries, waits)."""
        stats = services.stats
        if stats is None:
            return
        self.provider["calls"] += stats.provider_calls
        self.provider["retries"] += stats.retries
        self.provider["rate_limited"] += stats.rate_limited
        self.provider["connect_timeouts"] += stats.connect_timeouts
        self.provider["waited_s"] += stats.waited_s

    @property
    def stopped(self) -> bool:
        return bool(self.blocked_streak >= self.args.stop_after_blocked)

    def sample(self, stage: str) -> None:
        self.report.sample({**resource_guard.snapshot(stage), **self.tracker.take()})

    def estimate(self) -> int:
        return int(self.prompt_estimate + self.args.max_new_tokens)


def llm_section(
    base_url: str,
    model: str,
    key_env: str,
    window: int,
    timeout: float,
    retries: int,
    max_new_tokens: int,
    max_wait: float = 30.0,
    connect_timeout: float = 10.0,
) -> str:
    return (
        '[llm]\nenabled = true\nprovider = "openai_compat"\n'
        f'model = "{model}"\nbase_url = "{base_url}"\napi_key_env = "{key_env}"\n'
        f"context_window = {window}\nmax_new_tokens = {max_new_tokens}\n"
        f"request_timeout_s = {timeout}\nconnect_timeout_s = {connect_timeout}\n"
        f"max_retries = {retries}\nmax_retry_wait_s = {max_wait}\n"
        # a rejected reply is kept (a short excerpt) so a failure can be read afterwards
        "[answer]\nkeep_rejected_text = true\n"
    )


def llm_for(args: argparse.Namespace, *, base_url: str | None = None, model: str | None = None,
            timeout: float = 120.0, retries: int | None = None) -> str:  # fmt: skip
    return llm_section(
        base_url or args.base_url,
        model or args.model,
        args.api_key_env,
        args.context_window,
        timeout,
        args.max_retries if retries is None else retries,
        args.max_new_tokens,
        args.max_retry_wait_s,
        args.connect_timeout_s,
    )


def query_of(services: Any, text: str) -> RetrievalQuery:
    defaults = services.defaults
    return RetrievalQuery(
        request_id=services.ids.request_id(), text=text, mode=defaults.mode,
        top_k=defaults.top_k, candidate_k=max(defaults.candidate_k, defaults.top_k),
    )  # fmt: skip


def settle(answer: PipelineAnswer) -> str:
    return answer.status.value + (f":{answer.error.code.value}" if answer.error else "")


def marker_forms(text: str) -> dict[str, int]:
    """Which ways of writing a citation a reply used: what a rejected reply looked like."""
    return {name: len(rx.findall(text)) for name, rx in _MARKER_FORMS.items() if rx.search(text)}


def diagnostic(question_id: str, answer: PipelineAnswer) -> dict[str, Any]:
    """What a failed or odd answer needs to be understood. The text of a rejected reply is kept
    (a short excerpt: the corpus is public synthetic text); no header and no key is ever here."""
    d = answer.diagnostics
    line: dict[str, Any] = {
        "question": question_id,
        "status": answer.status.value,
        "error_code": None if answer.error is None else answer.error.code.value,
        "error_stage": None if answer.error is None else answer.error.stage,
        "error_message": None if answer.error is None else answer.error.message,
        "llm_called": d.llm_called,
        "attempts": d.attempts,
        "prompt_tokens": None if d.usage is None else d.usage.prompt_tokens,
        "completion_tokens": None if d.usage is None else d.usage.completion_tokens,
        "warnings": list(d.warnings),
        "reasons": list(answer.reasons),
        "total_ms": d.total_ms,
        "stage_ms": dict(d.stage_ms),
        "answer_chars": len(answer.text),
    }
    if answer.raw_text:
        line["rejected_excerpt"] = " ".join(answer.raw_text.split())[:300]
        line["marker_forms"] = marker_forms(answer.raw_text)
    return line


def question_outcome(answer: PipelineAnswer, answerable: bool) -> tuple[Outcome, str]:
    if answer.error is not None and answer.error.code.value in BLOCKING:
        return Outcome.BLOCKED, f"stopped by {answer.error.code.value}"
    if answerable:
        ok = answer.status is AskStatus.ANSWERED
        return (Outcome.PASS if ok else Outcome.FAIL), settle(answer)
    ok = answer.status in (AskStatus.INSUFFICIENT_EVIDENCE, AskStatus.UNVERIFIED)
    return (Outcome.PASS if ok else Outcome.FAIL), settle(answer)


class Recording:
    """Wraps a pipeline and keeps what each answer reports. It paces nothing: the wait for a
    rate limit happens before the clock of a question starts, so a latency never contains it."""

    def __init__(self, pipeline: Any, run: Run) -> None:
        self._pipeline = pipeline
        self._run = run

    async def ask(self, query: RetrievalQuery) -> PipelineAnswer:
        run = self._run
        answer: PipelineAnswer = await self._pipeline.ask(query)
        usage = answer.diagnostics.usage
        spent = 0 if usage is None else usage.prompt_tokens + usage.completion_tokens
        run.tokens_spent += spent
        run.tokens_questions += spent
        if usage is not None and usage.prompt_tokens:
            run.prompt_estimate = max(run.prompt_estimate, usage.prompt_tokens)
        blocked = answer.error is not None and answer.error.code is ErrorCode.E_RATE_LIMITED
        run.blocked_streak = run.blocked_streak + 1 if blocked else 0
        run.answers.append(answer)
        return answer


async def ask_questions(
    run: Run, services: Any, answerable: list[Any], unanswerable: list[Any]
) -> tuple[list[AnswerRecord], int]:
    """Every question one by one: paced, saved, and abandoned once the provider keeps refusing."""
    judge = LexicalJudge()
    recording = Recording(services.pipeline, run)
    records: list[AnswerRecord] = []
    not_asked = 0
    for question in [*answerable, *unanswerable]:
        case = f"question {question.id}"
        if run.stopped:
            not_asked += 1
            run.report.question(
                {"question": question.id, "outcome": Outcome.BLOCKED.value,
                 "detail": "not asked: the provider kept rate limiting"}
            )  # fmt: skip
            continue
        run.report.begin(case)
        run.sample(f"before {case}")
        reservation = await run.pacer.reserve(run.estimate())  # outside the question's own clock
        run.requests += 1
        try:
            record = (
                await evaluate_answers(
                    recording, [question], judge, lambda q: query_of(services, q.question)
                )
            )[0]
        except BaseException:
            reservation.settle(run.estimate() // 2)  # cancelled or broken: the cost is unknown
            raise
        records.append(record)
        answer = run.answers[-1]
        usage = answer.diagnostics.usage
        reservation.settle(0 if usage is None else usage.prompt_tokens + usage.completion_tokens)
        outcome, detail = question_outcome(answer, question.answerable)
        run.report.question(
            {**diagnostic(question.id, answer), "outcome": outcome.value, "detail": detail}
        )
        run.report.done()
        run.sample(f"after {case}")
    return records, not_asked


def conclude_questions(
    run: Run, records: list[AnswerRecord], answerable: list[Any], unanswerable: list[Any],
    not_asked: int,
) -> None:  # fmt: skip
    report = run.report
    judge = LexicalJudge()
    if records:
        report.numbers["quality_exploratory"] = asdict(
            summarize_records(records, judge_id=judge.judge_id)
        )
    by_id = {r.question_id: r for r in records}
    blocked = not_asked + sum(r.error_code in BLOCKING for r in records)
    wanted = len(answerable) + len(unanswerable)
    ok = [by_id[q.id].status for q in answerable if q.id in by_id]
    answered = sum(s is AskStatus.ANSWERED for s in ok)
    only = Outcome.BLOCKED if blocked else None
    report.add(
        "generation and citation validation",
        only or (Outcome.PASS if answered >= max(1, len(ok) // 2) else Outcome.FAIL),
        f"{answered} of {len(ok)} answerable questions answered with valid citations"
        + (f"; {blocked} of {wanted} questions blocked by a limit, not judged" if blocked else ""),
    )
    errors = [r for r in records if r.status is AskStatus.ERROR and r.error_code not in BLOCKING]
    codes = sorted({r.error_code or "?" for r in errors})
    report.add(
        "no provider error in the normal run",
        (Outcome.PASS if not errors else Outcome.FAIL) if not blocked else Outcome.BLOCKED,
        f"{len(errors)} errors {codes}" + (f"; {blocked} blocked" if blocked else ""),
    )
    refused = [by_id[q.id].status for q in unanswerable if q.id in by_id]
    settled = sum(s in (AskStatus.INSUFFICIENT_EVIDENCE, AskStatus.UNVERIFIED) for s in refused)
    report.add(
        "insufficient evidence is reported, not invented",
        Outcome.BLOCKED if blocked else (Outcome.PASS if settled == len(refused) else Outcome.FAIL),
        f"{settled} of {len(refused)} unanswerable questions ended as insufficient evidence or "
        "unverified (an 'answered' here is a finding to read, see the numbers)",
    )


async def paced_final(
    run: Run, services: Any, text: str, *, verified_only: bool
) -> tuple[list[str], PipelineAnswer | None]:
    reservation = await run.pacer.reserve(run.estimate())
    run.requests += 1
    kinds: list[str] = []
    final: PipelineAnswer | None = None
    async for event in services.pipeline.stream(
        query_of(services, text), verified_only=verified_only
    ):
        kinds.append(type(event).__name__)
        if type(event).__name__ == "FinalEvent":
            final = event.answer
    usage = None if final is None else final.diagnostics.usage
    spent = 0 if usage is None else usage.prompt_tokens + usage.completion_tokens
    reservation.settle(spent)
    run.tokens_spent += spent
    return kinds, final


async def stream_and_cancel(run: Run, services: Any, text: str) -> None:
    report = run.report
    if run.stopped:
        for name in (
            "streaming ends with one authoritative final event",
            "cancellation releases the request and the pipeline still answers",
        ):
            report.add(name, Outcome.BLOCKED, "not run: the provider kept rate limiting")
        return
    # streaming: verified text arrives once, the final event is authoritative
    name = "streaming ends with one authoritative final event"
    report.begin(name)
    kinds, final = await paced_final(run, services, text, verified_only=True)
    if final is not None and final.error is not None and final.error.code.value in BLOCKING:
        outcome = Outcome.BLOCKED
    else:
        good = final is not None and kinds.count("FinalEvent") == 1 and kinds[-1] == "FinalEvent"
        outcome = Outcome.PASS if good else Outcome.FAIL
    report.add(name, outcome, " > ".join(dict.fromkeys(kinds)))
    run.sample(f"after {name}")

    # cancellation: stop reading after the first live event; the slot must come back
    name = "cancellation releases the request and the pipeline still answers"
    report.begin(name)
    reservation = await run.pacer.reserve(run.estimate())
    run.requests += 1

    async def read_one() -> None:
        async for _ in services.pipeline.stream(query_of(services, text), verified_only=False):
            await asyncio.sleep(3600)

    task = asyncio.create_task(read_one())
    await asyncio.sleep(0.3)
    task.cancel()
    try:
        await task
        cancelled = False
    except asyncio.CancelledError:
        cancelled = True
    reservation.settle(run.estimate() // 2)
    again_wait = await run.pacer.reserve(run.estimate())
    run.requests += 1
    answer = await asyncio.wait_for(services.pipeline.ask(query_of(services, text)), timeout=300)
    usage = answer.diagnostics.usage
    spent = 0 if usage is None else usage.prompt_tokens + usage.completion_tokens
    again_wait.settle(spent)
    run.tokens_spent += spent
    blocked = answer.error is not None and answer.error.code.value in BLOCKING
    healthy = answer.status is not AskStatus.ERROR
    report.add(
        name,
        Outcome.BLOCKED
        if blocked and cancelled
        else (Outcome.PASS if cancelled and healthy else Outcome.FAIL),
        f"cancelled={cancelled}, next request {settle(answer)}",
    )
    run.sample(f"after {name}")


async def main_checks(
    run: Run, container: DefaultContainer, config: Path, db: Path,
    answerable: list[Any], unanswerable: list[Any],
) -> None:  # fmt: skip
    """The checks that need a working pipeline; its services live and die inside this function, so
    their models and connections are released before the next stage loads its own."""
    report = run.report
    with container.ask(config, db) as services:
        report.begin("retrieval returns evidence")
        outcome = await services.search.retrieval.search(query_of(services, answerable[0].question))
        found = {h.chunk_ref.document_id for h in outcome.result.hits}
        report.add(
            "retrieval returns evidence", bool(outcome.result.hits), f"{len(found)} documents"
        )
        run.sample("after retrieval")
        records, not_asked = await ask_questions(run, services, answerable, unanswerable)
        conclude_questions(run, records, answerable, unanswerable, not_asked)
        await stream_and_cancel(run, services, answerable[0].question)
        run.absorb(services)


async def error_variant(
    run: Run, container: DefaultContainer, work: Path, db: Path,
    label: str, env: dict[str, str], base_url: str, model: str, timeout: float, question: str,
) -> str:  # fmt: skip
    args = run.args
    config = work / "rag-error.toml"
    write_config(config, args.embed_dir.resolve(), 'mode = "dense"')
    config.write_text(
        config.read_text()
        + llm_for(args, base_url=base_url, model=model, timeout=timeout, retries=0),
        encoding="utf-8",
    )
    previous = {k: os.environ.get(k) for k in env}
    os.environ.update(env)
    try:
        with container.ask(config, db) as services:
            answer = await services.pipeline.ask(query_of(services, question))
            run.absorb(services)
    finally:
        for key, value in previous.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
    text = json.dumps(
        {
            "status": answer.status.value,
            "error": None if answer.error is None else answer.error.message,
        }
    )
    name = f"{label} is a clean error"
    run.report.add(
        name,
        answer.status is AskStatus.ERROR and answer.error is not None and run.secret not in text,
        settle(answer),
    )
    run.sample(f"after {name}")
    return text


async def error_checks(run: Run, container: DefaultContainer, work: Path, db: Path,
                       question: str) -> None:  # fmt: skip
    args = run.args
    variants: list[tuple[str, dict[str, str], str, str, float]] = [
        ("a wrong key", {args.api_key_env: "wrong-key-for-the-check"}, args.base_url, args.model, 60.0),
        ("an unknown model", {}, args.base_url, "no-such-model-" + args.model, 60.0),
        ("an unreachable server", {}, "http://127.0.0.1:9/v1", args.model, 5.0),
    ]  # fmt: skip
    seen = []
    for label, env, base_url, model, timeout in variants:
        run.report.begin(f"{label} is a clean error")
        seen.append(
            await error_variant(
                run, container, work, db, label, env, base_url, model, timeout, question
            )
        )
    run.report.add("the key appears in no error text", not any(run.secret in text for text in seen))


def parse(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--approved", action="store_true", help="the owner approved this provider")
    parser.add_argument("--embed-dir", type=Path, required=True)
    parser.add_argument("--base-url", required=True)
    parser.add_argument("--model", required=True)
    parser.add_argument("--api-key-env", default="RAG_LLM_API_KEY")
    parser.add_argument("--context-window", type=int, default=8192)
    parser.add_argument(
        "--max-new-tokens",
        type=int,
        default=1024,
        help="cap per answer; a reasoning model spends it on hidden thought first",
    )
    parser.add_argument("--max-retries", type=int, default=2, help="retries per model call")
    parser.add_argument(
        "--connect-timeout-s",
        type=float,
        default=15.0,
        help="wait for the connection to the provider; only a timeout of this kind is retried",
    )
    parser.add_argument(
        "--max-retry-wait-s",
        type=float,
        default=90.0,
        help="longest single wait for a rate limit; a longer Retry-After ends the call at once",
    )
    parser.add_argument("--tokens-per-minute", type=float, default=None)
    parser.add_argument("--requests-per-minute", type=float, default=None)
    parser.add_argument("--min-interval-s", type=float, default=0.0)
    parser.add_argument(
        "--prompt-tokens-estimate",
        type=int,
        default=3000,
        help="prompt size assumed until the first answer reports a real one",
    )
    parser.add_argument(
        "--stop-after-blocked",
        type=int,
        default=3,
        help="rate-limited questions in a row after which no more are asked",
    )
    parser.add_argument("--corpus", type=Path, default=PUBLIC / "mini_v1")
    parser.add_argument(
        "--dataset", type=Path, default=ROOT / "eval/datasets/retrieval_mini_v2.json"
    )
    parser.add_argument("--output", type=Path, default=ROOT / "eval_runs" / "llm_e2e_report.json")
    parser.add_argument(
        "--skip-memory-gate", action="store_true", help="for tests with a mocked embedder"
    )
    return parser.parse_args(argv)


def arm_watchdog(report: DurableReport) -> None:
    """Stop the process if free memory runs out, but write the report first."""
    resource_guard.watchdog(
        on_trip=lambda: report.interrupt("memory watchdog: free memory fell below 0.45 GiB")
    )


def run_checks(run: Run, container: DefaultContainer, corpus: Path) -> None:
    args, report = run.args, run.report
    dataset = load_dataset(args.dataset)
    answerable = [q for q in dataset.questions if q.answerable][:ANSWERABLE]
    unanswerable = [q for q in dataset.questions if not q.answerable][:UNANSWERABLE]
    with tempfile.TemporaryDirectory(prefix="rag-llm-e2e-") as folder:
        work = Path(folder)
        config, db = work / "rag.toml", work / "rag.db"
        write_config(config, args.embed_dir.resolve(), 'mode = "dense"')
        config.write_text(config.read_text() + llm_for(args), encoding="utf-8")
        prefix = ["--config", str(config), "--db", str(db)]
        ingest = [["source", "add", "corpus", str(corpus)], ["ingest", "corpus", "--json"]]
        run.sample("start")
        report.begin("ingestion")
        ingested = all(rag([*prefix, *step], container=container) == 0 for step in ingest)
        report.add("ingestion", ingested)
        run.sample("after ingestion")
        if not ingested:
            for name in (
                "retrieval returns evidence",
                "generation and citation validation",
                "no provider error in the normal run",
                "insufficient evidence is reported, not invented",
                "streaming ends with one authoritative final event",
                "cancellation releases the request and the pipeline still answers",
            ):
                report.add(name, Outcome.BLOCKED, "not run: ingestion failed")
            return
        asyncio.run(main_checks(run, container, config, db, answerable, unanswerable))
        asyncio.run(error_checks(run, container, work, db, answerable[0].question))


def main(argv: list[str] | None = None, *, container: DefaultContainer | None = None) -> int:
    args = parse(argv)
    if not args.approved:
        print(
            "refused: pass --approved once the owner has agreed to use this provider",
            file=sys.stderr,
        )
        return 3
    corpus = args.corpus.resolve()
    if PUBLIC.resolve() not in corpus.parents:
        print(
            "refused: only a public corpus under eval/corpus may be sent to a provider",
            file=sys.stderr,
        )
        return 3
    secret = os.environ.get(args.api_key_env, "")
    if not secret:
        print(f"refused: the environment variable {args.api_key_env} is not set", file=sys.stderr)
        return 3
    if not args.skip_memory_gate:
        resource_guard.require(1.2, what="the embedding model")

    report = DurableReport(
        args.output,
        {
            "provider_base_url": args.base_url,
            "model": args.model,
            "max_new_tokens": args.max_new_tokens,
            "corpus": str(corpus.relative_to(ROOT)),
            "pacing": {
                "tokens_per_minute": args.tokens_per_minute,
                "requests_per_minute": args.requests_per_minute,
                "min_interval_s": args.min_interval_s,
                "max_retries": args.max_retries,
                "max_retry_wait_s": args.max_retry_wait_s,
                "connect_timeout_s": args.connect_timeout_s,
            },
            "note": "a hosted provider does not show that a local Ollama server works",
        },
        secret,
    )
    tracker = resource_guard.Tracker()
    tracker.start()
    if not args.skip_memory_gate:
        arm_watchdog(report)
    pacer = Pacer(
        requests_per_minute=args.requests_per_minute,
        tokens_per_minute=args.tokens_per_minute,
        min_interval_s=args.min_interval_s,
    )
    run = Run(args, report, pacer, tracker, secret, args.prompt_tokens_estimate)

    def on_term(signum: int, _frame: FrameType | None) -> None:
        raise KeyboardInterrupt(f"signal {signum}")

    previous = signal.signal(signal.SIGTERM, on_term)
    code = 1
    try:
        run_checks(run, container or DefaultContainer(), corpus)
    except KeyboardInterrupt as stop:
        report.interrupt(f"interrupted: {stop or 'keyboard'}")
        code = 130
    except Exception as exc:
        # the failure is the result: it is written down, shown, and the run does not pass
        print(redact(traceback.format_exc(), secret), file=sys.stderr)
        report.fail_run(type(exc).__name__, str(exc))
        report.add("the run finished without an exception", False, type(exc).__name__)
    finally:
        signal.signal(signal.SIGTERM, previous)
        report.numbers["pacing_waited_s"] = round(pacer.waited_s, 2)
        report.numbers["provider_requests_started"] = run.requests
        report.numbers["tokens_spent"] = run.tokens_spent
        report.numbers["tokens_questions"] = run.tokens_questions
        report.numbers["provider"] = {k: round(v, 2) for k, v in run.provider.items()}
        report.finish()
        run.sample("end")
    print(report.text())
    if code == 130:
        return code
    return 0 if report.passed else 1


if __name__ == "__main__":
    sys.exit(main())
