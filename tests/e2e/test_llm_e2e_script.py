"""The real-provider check script, run against a fake OpenAI-compatible server.

This tests the script, not a provider: a scripted endpoint answers with citations, refuses what the
dataset marks unanswerable, rejects a wrong key or an unknown model, and the script has to report
every stage, keep the key out of its output and refuse to start without approval or on a corpus that
is not public.
"""

from __future__ import annotations

import asyncio
import importlib.util
import json
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import httpx
import pytest

from rag_engine.context.prompt import REFUSAL_SENTINEL
from rag_engine.evaluation.dataset import load_dataset
from rag_engine.testing import HashingEmbedder

pytestmark = pytest.mark.e2e

ROOT = Path(__file__).resolve().parents[2]
KEY = "-".join(["fake", "credential", "for", "tests"])  # built, so no scanner mistakes it for a key
DIGEST = "9" * 64
MODEL = "fake-model"
FIRST = re.compile(r"\[E1\][^\n]*\n([^\n]+)")


def load_script() -> Any:
    sys.path.insert(0, str(ROOT / "eval" / "scripts"))
    spec = importlib.util.spec_from_file_location("llm_e2e", ROOT / "eval/scripts/llm_e2e.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["llm_e2e"] = module  # dataclasses look their module up here
    spec.loader.exec_module(module)
    return module


class Fake:
    """What the fake provider saw and how it is told to misbehave."""

    def __init__(self) -> None:
        self.seen: list[httpx.Request] = []
        self.chat = 0  # authorised chat calls received
        self.limited = 0  # of those, answered with 429
        self.limit_first = 0  # the first N chat calls get a 429
        self.always_limited = False
        self.terse_first = 0  # the first N chat calls answer with a correct but too short reply
        self.on_chat: Any = None  # called with the number of the chat call, before it is answered


def install(monkeypatch: pytest.MonkeyPatch, unanswerable: list[str]) -> Fake:
    embedder = HashingEmbedder(32)
    fake = Fake()
    seen = fake.seen

    def completion(body: dict[str, Any]) -> str:
        prompt = " ".join(str(m.get("content", "")) for m in body["messages"])
        if any(q in prompt for q in unanswerable):
            return REFUSAL_SENTINEL
        match = FIRST.search(prompt)
        quote = " ".join(match.group(1).split()[:14]) if match else "nothing"
        return f"{quote} [E1]."

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.url.host == "127.0.0.1" and request.url.port == 9:
            raise httpx.ConnectError("refused", request=request)
        path = request.url.path
        if path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": "test", "digest": DIGEST}]})
        if path == "/api/embed":
            texts = json.loads(request.content)["input"]
            with ThreadPoolExecutor(max_workers=1) as pool:
                vectors = pool.submit(asyncio.run, embedder.embed_documents(texts)).result()
            return httpx.Response(200, json={"embeddings": vectors.tolist()})
        assert path == "/v1/chat/completions"
        if request.headers.get("authorization") != f"Bearer {KEY}":
            return httpx.Response(401, json={"error": {"message": f"bad key {KEY}"}})
        body = json.loads(request.content)
        if body["model"] != MODEL:
            return httpx.Response(404, json={"error": {"message": "model not found"}})
        fake.chat += 1
        if fake.on_chat is not None:
            fake.on_chat(fake.chat)
        if fake.always_limited or fake.chat <= fake.limit_first:
            fake.limited += 1
            return httpx.Response(
                429, json={"error": {"message": "rate limit"}}, headers={"retry-after": "0.05"}
            )
        text = completion(body)
        if fake.chat <= fake.terse_first and not body.get("stream"):
            text = "14 days [E1]"
        if body.get("stream"):
            chunks = [
                {"choices": [{"delta": {"content": text[i : i + 8]}, "finish_reason": None}]}
                for i in range(0, len(text), 8)
            ]
            lines = [f"data: {json.dumps(c)}\n\n" for c in chunks]
            return httpx.Response(200, content="".join(lines) + "data: [DONE]\n\n")
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": text}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 120, "completion_tokens": 12},
            },
        )

    real = httpx.AsyncClient
    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        lambda **kw: real(
            base_url=kw["base_url"],
            headers=kw.get("headers"),
            transport=httpx.MockTransport(handler),
        ),
    )
    return fake


def configure(script: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    def write_config(path: Path, _model_dir: Path, retrieval: str) -> None:
        path.write_text(
            '[parsing]\nisolate = []\n[embedding]\nenabled = true\nprovider = "ollama"\n'
            f'model = "test"\nrevision = "{DIGEST}"\ndimension = 32\nbase_url = "http://embed.test"\n'
            f"[retrieval]\n{retrieval}\n",
            encoding="utf-8",
        )

    monkeypatch.setattr(script, "write_config", write_config)


@pytest.fixture(autouse=True)
def no_real_memory_checks(monkeypatch: pytest.MonkeyPatch) -> list[Any]:
    """The memory gate and watchdog of the real script are not the subject here (and a watchdog
    that trips would kill the test run): the watchdog's callback is captured instead."""
    tripped: list[Any] = []
    guard = load_script().resource_guard
    monkeypatch.setattr(guard, "require", lambda *_a, **_k: None)
    monkeypatch.setattr(guard, "watchdog", lambda on_trip=None: tripped.append(on_trip))
    return tripped


def args(tmp_path: Path, *extra: str) -> list[str]:
    return [
        "--approved", "--embed-dir", str(tmp_path), "--base-url", "http://llm.test/v1",
        "--model", MODEL, "--api-key-env", "FAKE_KEY", "--skip-memory-gate", *extra,
    ]  # fmt: skip


def test_the_script_checks_every_stage_and_never_prints_the_key(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    script = load_script()
    configure(script, monkeypatch)
    monkeypatch.setenv("FAKE_KEY", KEY)
    dataset = load_dataset(ROOT / "eval/datasets/retrieval_mini_v2.json")
    install(monkeypatch, [q.question for q in dataset.questions if not q.answerable])
    out = tmp_path / "report.json"
    code = script.main(args(tmp_path, "--output", str(out)))
    printed = capsys.readouterr()
    report = json.loads(out.read_text())
    checks = {c["name"]: c for c in report["cases"]}
    assert KEY not in printed.out and KEY not in printed.err and KEY not in out.read_text()
    for name in (
        "ingestion", "retrieval returns evidence", "generation and citation validation",
        "insufficient evidence is reported, not invented",
        "streaming ends with one authoritative final event",
        "cancellation releases the request and the pipeline still answers",
        "a wrong key is a clean error", "an unknown model is a clean error",
        "an unreachable server is a clean error", "the key appears in no error text",
    ):  # fmt: skip
        assert checks[name]["outcome"] == "PASS", checks[name]
    assert code == 0 and report["all_passed"] and report["state"] == "completed"
    assert "Ollama" in report["note"]
    stages = {r["stage"] for r in report["resources"]}
    assert {"start", "after ingestion", "after retrieval", "end"} <= stages
    assert all(
        r["rss_mib"] > 0 and "fds" in r and "swap_used_mib" in r for r in report["resources"]
    )
    assert all(x["outcome"] == "PASS" for x in report["questions"])
    assert report["numbers"]["quality_exploratory"]["prompt_tokens"] > 0
    lines = report["questions"]  # one diagnostic line per asked question, with no text in it
    assert len(lines) == 14 and report["failure"] is None
    assert all(
        {"status", "attempts", "prompt_tokens", "warnings", "total_ms"} <= set(x) for x in lines
    )
    assert any(x["llm_called"] and x["attempts"] >= 1 for x in lines)


def test_a_failure_in_the_run_is_written_into_the_report_and_fails_the_exit_code(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    script = load_script()
    configure(script, monkeypatch)
    monkeypatch.setenv("FAKE_KEY", KEY)
    install(monkeypatch, [])

    async def broken(*_: Any, **__: Any) -> None:
        raise RuntimeError(f"Event loop is closed (key {KEY})")

    monkeypatch.setattr(script, "error_checks", broken)  # the last stage dies, like a bad shutdown
    out = tmp_path / "report.json"
    code = script.main(args(tmp_path, "--output", str(out)))
    printed = capsys.readouterr()
    report = json.loads(out.read_text())
    assert code == 1 and report["all_passed"] is False
    assert (
        report["failure"]["type"] == "RuntimeError"
        and "Event loop is closed" in report["failure"]["message"]
    )
    assert report["state"] == "failed"
    assert any(
        c["name"] == "ingestion" and c["outcome"] == "PASS" for c in report["cases"]
    )  # earlier stages kept
    assert len(report["questions"]) == 14
    assert KEY not in out.read_text() and KEY not in printed.out and KEY not in printed.err


def test_it_refuses_without_approval_a_private_corpus_or_a_key(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    script = load_script()
    monkeypatch.setenv("FAKE_KEY", KEY)
    no_approval = [a for a in args(tmp_path) if a != "--approved"]
    assert script.main(no_approval) == 3 and "--approved" in capsys.readouterr().err
    private = tmp_path / "private"
    private.mkdir()
    assert script.main(args(tmp_path, "--corpus", str(private))) == 3
    assert "public corpus" in capsys.readouterr().err
    monkeypatch.delenv("FAKE_KEY")
    assert script.main(args(tmp_path)) == 3 and "is not set" in capsys.readouterr().err


# ------------------------------------------------------------------- rate limits and stops


def run_script(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *extra: str
) -> tuple[Fake, dict[str, Any], int]:
    script = load_script()
    configure(script, monkeypatch)
    monkeypatch.setenv("FAKE_KEY", KEY)
    dataset = load_dataset(ROOT / "eval/datasets/retrieval_mini_v2.json")
    fake = install(monkeypatch, [q.question for q in dataset.questions if not q.answerable])
    out = tmp_path / "report.json"
    fake.out = out  # type: ignore[attr-defined]
    return fake, {"script": script, "out": out}, 0


def go(tmp_path: Path, fake: Fake, ctx: dict[str, Any], *extra: str) -> tuple[dict[str, Any], int]:
    code = ctx["script"].main(args(tmp_path, "--output", str(ctx["out"]), *extra))
    return json.loads(ctx["out"].read_text()), code


def test_a_rate_limit_is_waited_out_and_the_run_still_passes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake, ctx, _ = run_script(tmp_path, monkeypatch)
    fake.limit_first = 2  # the provider says "wait 0.05 s" twice, then answers
    report, code = go(tmp_path, fake, ctx)
    assert fake.limited == 2 and code == 0 and report["all_passed"]
    provider = report["numbers"]["provider"]  # every call and retry is counted where it was made
    assert provider["rate_limited"] == 2 and provider["retries"] == 2
    assert provider["calls"] >= report["numbers"]["provider_requests_started"] + 2
    assert all(x["outcome"] == "PASS" for x in report["questions"])


def test_a_provider_that_keeps_limiting_blocks_the_questions_and_the_run_stops_asking(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake, ctx, _ = run_script(tmp_path, monkeypatch)
    fake.always_limited = True
    report, code = go(tmp_path, fake, ctx, "--max-retries", "1", "--stop-after-blocked", "3")
    assert code == 1 and report["all_passed"] is False and report["state"] == "completed"
    outcomes = [x["outcome"] for x in report["questions"]]
    assert outcomes == ["BLOCKED"] * 14  # three tried, the rest not asked: none counted as passed
    asked = [x for x in report["questions"] if "not asked" not in x.get("detail", "")]
    assert len(asked) == 3 and fake.limited == 3 * 2  # bounded: three questions, two calls each
    assert all(x["llm_called"] and x["attempts"] == 1 for x in asked)  # the failed call is counted
    assert all(x["error_code"] == "E_RATE_LIMITED" for x in asked)
    by_name = {c["name"]: c for c in report["cases"]}
    for name in (
        "generation and citation validation",
        "streaming ends with one authoritative final event",
        "cancellation releases the request and the pipeline still answers",
    ):
        assert by_name[name]["outcome"] == "BLOCKED", by_name[name]
    assert by_name["a wrong key is a clean error"]["outcome"] == "PASS"  # needs no quota
    assert report["counts"]["BLOCKED"] >= 5 and report["counts"]["FAIL"] == 0


def test_pacing_spaces_the_requests_and_says_how_long_it_waited(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake, ctx, _ = run_script(tmp_path, monkeypatch)
    script = ctx["script"]
    now = [0.0]  # a clock that moves only when the pacer sleeps: the run's own speed is irrelevant

    async def sleep(seconds: float) -> None:
        now[0] += seconds

    real = script.Pacer
    monkeypatch.setattr(script, "Pacer", lambda **kw: real(**kw, clock=lambda: now[0], sleep=sleep))
    report, code = go(tmp_path, fake, ctx, "--min-interval-s", "0.1")
    requests = report["numbers"]["provider_requests_started"]
    assert code == 0 and requests >= 15
    assert report["numbers"]["pacing_waited_s"] == pytest.approx(0.1 * (requests - 1), abs=0.01)
    assert report["pacing"]["min_interval_s"] == 0.1


def test_the_watchdog_leaves_a_report_that_names_the_interrupted_question(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, no_real_memory_checks: list[Any]
) -> None:
    fake, ctx, _ = run_script(tmp_path, monkeypatch)
    on_disk: dict[str, Any] = {}

    def trip(number: int) -> None:
        if number == 3:  # the memory watchdog fires while the third question is being answered
            no_real_memory_checks[-1]()
            on_disk.update(json.loads(ctx["out"].read_text()))

    fake.on_chat = trip
    script = ctx["script"]
    code = script.main(
        [a for a in args(tmp_path, "--output", str(ctx["out"])) if a != "--skip-memory-gate"]
    )
    assert on_disk["state"] == "interrupted" and on_disk["all_passed"] is False
    stopped = [c for c in on_disk["cases"] if c["outcome"] == "INTERRUPTED"]
    assert len(stopped) == 1 and stopped[0]["name"].startswith("question ")
    assert "watchdog" in stopped[0]["detail"]
    assert len(on_disk["questions"]) == 2 and code == 1  # the two finished ones were already saved


def test_the_exit_by_signal_is_recorded_as_interrupted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake, ctx, _ = run_script(tmp_path, monkeypatch)

    def stop(number: int) -> None:
        if number == 2:
            raise KeyboardInterrupt("signal 15")

    fake.on_chat = stop
    report, code = go(tmp_path, fake, ctx)
    assert code == 130 and report["state"] == "interrupted"
    assert any(c["outcome"] == "INTERRUPTED" for c in report["cases"])


def test_the_latency_of_a_question_does_not_include_the_pacing_wait(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """One virtual clock moves only when the pacer sleeps, and both the pacer and the question's
    stopwatch read it: how fast this machine runs the script cannot change the outcome (the pacer
    waits for the gap minus the time a question took, so a real clock made the total wait depend on
    the load). A wait that leaked into a question's clock would show up as a whole gap."""
    fake, ctx, _ = run_script(tmp_path, monkeypatch)
    script = ctx["script"]
    now = [0.0]

    async def sleep(seconds: float) -> None:
        now[0] += seconds

    real_pacer, real_evaluate = script.Pacer, script.evaluate_answers
    monkeypatch.setattr(
        script, "Pacer", lambda **kw: real_pacer(**kw, clock=lambda: now[0], sleep=sleep)
    )
    monkeypatch.setattr(
        script,
        "evaluate_answers",
        lambda *a, **kw: real_evaluate(*a, **kw, clock=lambda: now[0]),
    )
    report, code = go(tmp_path, fake, ctx, "--min-interval-s", "0.3")
    quality = report["numbers"]["quality_exploratory"]
    requests = report["numbers"]["provider_requests_started"]
    assert code == 0 and requests >= 15
    assert report["numbers"]["pacing_waited_s"] == pytest.approx(0.3 * (requests - 1), abs=0.01)
    assert quality["latency_max_s"] == 0.0  # the waits happen before a question's clock starts


def test_a_rejected_terse_reply_is_kept_in_the_report_and_the_retry_succeeds(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake, ctx, _ = run_script(tmp_path, monkeypatch)
    fake.terse_first = 1
    report, code = go(tmp_path, fake, ctx)
    first = report["questions"][0]
    assert code == 0 and first["outcome"] == "PASS" and first["attempts"] == 2
    note = next(w for w in first["warnings"] if w.startswith("attempt1"))
    assert "reason=short" in note and "text='14 days [E1]'" in note
    summary = report["numbers"]["quality_exploratory"]["end_to_end"]
    assert (
        summary["questions"] == 14 and summary["error_rate"] == 0.0 and summary["coverage"] == 1.0
    )


def test_the_connection_timeout_is_an_option_of_the_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    script = load_script()
    assert (
        script.llm_section("http://x", "m", "K", 8192, 120.0, 2, 256, 30.0, 15.0).count(
            "connect_timeout_s = 15.0"
        )
        == 1
    )
    fake, ctx, _ = run_script(tmp_path, monkeypatch)
    _, code = go(tmp_path, fake, ctx, "--connect-timeout-s", "20")
    assert code == 0


def test_the_token_total_includes_the_stream_and_the_follow_up_request(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake, ctx, _ = run_script(tmp_path, monkeypatch)
    report, code = go(tmp_path, fake, ctx)
    asked = sum(q["prompt_tokens"] + q["completion_tokens"] for q in report["questions"])
    quality = report["numbers"]["quality_exploratory"]
    assert code == 0 and asked == quality["prompt_tokens"] + quality["completion_tokens"]
    # the streamed answer and the request after the cancellation spent tokens too
    assert report["numbers"]["tokens_spent"] > asked
    assert report["numbers"]["tokens_questions"] == asked
