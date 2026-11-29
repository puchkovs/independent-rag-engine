"""The helpers of the live check: durable report, pacing and resource snapshots."""

from __future__ import annotations

import asyncio
import importlib.util
import json
import os
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[2]
KEY = "-".join(["fake", "credential", "for", "tests"])


def script(name: str) -> ModuleType:
    sys.path.insert(0, str(ROOT / "eval" / "scripts"))
    spec = importlib.util.spec_from_file_location(name, ROOT / "eval" / "scripts" / f"{name}.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


# ------------------------------------------------------------------------ durable report


def make_report(tmp_path: Path) -> tuple[Any, Any, Path]:
    module: Any = script("e2e_report")
    path = tmp_path / "report.json"
    return module, module.DurableReport(path, {"model": "m"}, KEY), path


def test_every_case_is_on_disk_the_moment_it_ends(tmp_path: Path) -> None:
    module, report, path = make_report(tmp_path)
    assert json.loads(path.read_text())["state"] == "running"  # even before the first case
    report.add("ingestion", module.Outcome.PASS, "18 documents")
    assert [c["name"] for c in json.loads(path.read_text())["cases"]] == ["ingestion"]
    report.add("retrieval", module.Outcome.FAIL, "no hits")
    saved = json.loads(path.read_text())
    assert saved["counts"] == {"PASS": 1, "FAIL": 1, "BLOCKED": 0, "INTERRUPTED": 0}
    assert not list(tmp_path.glob("*.tmp"))  # nothing half-written is left beside it


def test_a_failed_write_leaves_the_previous_report_intact(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    module, report, path = make_report(tmp_path)
    report.add("ingestion", module.Outcome.PASS)
    before = path.read_text()

    def broken(*_: Any) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(os, "replace", broken)
    with pytest.raises(OSError, match="disk full"):
        report.add("retrieval", module.Outcome.PASS)
    assert path.read_text() == before and json.loads(before)["cases"][0]["name"] == "ingestion"


def test_the_stop_is_recorded_against_the_case_that_was_running(tmp_path: Path) -> None:
    module, report, path = make_report(tmp_path)
    report.add("ingestion", module.Outcome.PASS)
    report.begin("question q7")
    report.interrupt("memory watchdog: free memory below 0.45 GiB")
    saved = json.loads(path.read_text())
    assert saved["state"] == "interrupted" and saved["all_passed"] is False
    last = saved["cases"][-1]
    assert last["name"] == "question q7" and last["outcome"] == "INTERRUPTED"
    assert "watchdog" in saved["failure"]["message"]


def test_a_stop_between_cases_is_still_recorded(tmp_path: Path) -> None:
    module, report, path = make_report(tmp_path)
    report.add("ingestion", module.Outcome.PASS)
    report.interrupt("signal")
    saved = json.loads(path.read_text())
    assert saved["state"] == "interrupted" and saved["counts"]["INTERRUPTED"] == 1


def test_only_a_finished_run_with_every_case_passing_passes(tmp_path: Path) -> None:
    module, report, path = make_report(tmp_path)
    report.add("a", module.Outcome.PASS)
    assert json.loads(path.read_text())["all_passed"] is False  # still running
    report.finish()
    assert json.loads(path.read_text())["all_passed"] is True
    module2, other, path2 = make_report(tmp_path / "second")
    other.add("a", module2.Outcome.PASS)
    other.add("b", module2.Outcome.BLOCKED, "rate limit")
    other.finish()
    saved = json.loads(path2.read_text())
    assert saved["state"] == "completed" and saved["all_passed"] is False


def test_the_key_and_authorization_headers_never_reach_the_file(tmp_path: Path) -> None:
    module, report, path = make_report(tmp_path)
    report.add("a", module.Outcome.FAIL, f"401 for key {KEY}; Authorization: Bearer abc.def-123")
    report.question({"question": "q1", "error_message": f"bad {KEY}"})
    text = path.read_text()
    assert KEY not in text and "abc.def-123" not in text and "[redacted]" in text


# ------------------------------------------------------------------------------- pacing


class Clock:
    def __init__(self) -> None:
        self.now = 0.0
        self.slept: list[float] = []

    def __call__(self) -> float:
        return self.now

    async def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        self.now += seconds


def pacer(clock: Clock, **limits: float) -> Any:
    module: Any = script("pacing")
    return module.Pacer(clock=clock, sleep=clock.sleep, **limits)


def test_a_token_budget_spaces_requests_over_the_minute() -> None:
    clock = Clock()
    p = pacer(clock, tokens_per_minute=6000)
    for _ in range(6):
        asyncio.run(p.reserve(2500))  # two fit in a minute (5000), the third has to wait
    assert abs(sum(clock.slept) - 120.0) < 1.0  # six requests -> three windows, two waits


def test_a_request_budget_and_a_minimum_gap_apply_together() -> None:
    clock = Clock()
    p = pacer(clock, requests_per_minute=2, min_interval_s=1.0)
    for _ in range(3):
        asyncio.run(p.reserve(10))
    assert sum(clock.slept) >= 60.0 - 1.0  # the third request needs the first one to age out


def test_without_limits_nothing_waits() -> None:
    clock = Clock()
    p = pacer(clock)
    for _ in range(50):
        asyncio.run(p.reserve(100000))
    assert clock.slept == []


def test_a_single_request_larger_than_the_whole_budget_does_not_deadlock() -> None:
    clock = Clock()
    p = pacer(clock, tokens_per_minute=1000)
    asyncio.run(p.reserve(5000))
    asyncio.run(p.reserve(5000))
    assert sum(clock.slept) <= 61.0  # it waits for an empty window, then goes


def test_settling_with_the_real_cost_frees_the_unspent_reserve() -> None:
    clock = Clock()
    p = pacer(clock, tokens_per_minute=6000)
    first = asyncio.run(p.reserve(5000))
    first.settle(500)  # the answer was short
    asyncio.run(p.reserve(5000))
    assert clock.slept == []


# ---------------------------------------------------------------------- resource snapshots


def test_a_snapshot_has_the_numbers_a_memory_stop_needs() -> None:
    guard: Any = script("resource_guard")
    snap = guard.snapshot("after ingestion")
    assert snap["stage"] == "after ingestion"
    for key in ("rss_mib", "mem_available_mib", "swap_used_mib", "fds", "threads"):
        assert isinstance(snap[key], int | float) and snap[key] >= 0
    assert snap["threads"] >= 1 and snap["fds"] >= 3


def test_the_tracker_reports_the_extremes_between_two_snapshots() -> None:
    guard: Any = script("resource_guard")
    values = iter([4000, 1500, 3000])
    tracker = guard.Tracker(available=lambda: next(values) * 1024 * 1024)
    tracker.poll()
    tracker.poll()
    tracker.poll()
    window = tracker.take()
    assert window["window_min_available_mib"] == 1500
    assert tracker.take()["window_min_available_mib"] is None  # a new window starts empty
