"""Measure what the embedding queue changes, on the real E5 model.

``--sustained-s N`` runs the second kind of check instead: a bounded, longer load (clients in a
loop, some calls cancelled in the middle of the wait or of the inference) that counts the threads
that are physically inside the model at once and samples memory, threads and descriptors. It is a
stress test of the queue alone, not the system soak (``soak.py``: HTTP server, indexing, answers).

Sends N simultaneous query embeddings to the bare adapter and to the same adapter behind the
bounded queue, and records, for each, how many were served, how many were refused and why, the
latency of the served ones, the wall time of the burst and the resident memory. One process, one
machine, a handful of bursts: an indication of behaviour under overload, not a benchmark.

    uv run python eval/scripts/queue_probe.py --embed-dir data/models/multilingual-e5-small
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import random
import statistics
import tempfile
import threading
import time
from pathlib import Path

import resource_guard
from release_memory import rss_mib
from retrieval_eval import ROOT, write_config

from rag_engine.config import load_settings
from rag_engine.container import build_embedding
from rag_engine.domain import RagError
from rag_engine.embedding.bounded import BoundedEmbedder
from rag_engine.ports import EmbeddingProvider
from rag_engine.system import SystemClock

MODEL_GIB = 1.2  # resident memory measured for the E5 model
QUERIES = [
    "How often are the database backups taken?",
    "Who approves a travel expense above the limit?",
    "Когда открывается кафетерий?",
    "What is the retention period of laptop backups?",
]


async def one(provider: EmbeddingProvider, text: str) -> tuple[str, float]:
    started = time.perf_counter()
    try:
        await provider.embed_query(text)
    except RagError as error:
        reason = error.context.get("reason", "")
        return f"{error.code.value}:{reason}" if reason else error.code.value, 0.0
    return "ok", (time.perf_counter() - started) * 1000


async def burst(provider: EmbeddingProvider, size: int) -> dict[str, object]:
    began = time.perf_counter()
    results = await asyncio.gather(*(one(provider, QUERIES[i % len(QUERIES)]) for i in range(size)))
    wall = (time.perf_counter() - began) * 1000
    outcomes: dict[str, int] = {}
    for name, _ in results:
        outcomes[name] = outcomes.get(name, 0) + 1
    served = sorted(ms for name, ms in results if name == "ok")
    return {
        "concurrent": size,
        "outcomes": outcomes,
        "served_latency_ms": {
            "min": round(served[0], 1),
            "median": round(statistics.median(served), 1),
            "max": round(served[-1], 1),
        }
        if served
        else None,
        "wall_ms": round(wall, 1),
        "rss_mib": round(rss_mib(), 1),
    }


async def run(embed_dir: Path, sizes: list[int], repeats: int, waiting: int) -> dict[str, object]:
    with tempfile.TemporaryDirectory(prefix="rag-queue-") as folder:
        config = Path(folder) / "rag.toml"
        write_config(config, embed_dir, 'mode = "dense"')
        settings = load_settings(config).embedding.model_copy(
            update={"queue_max_waiting": waiting, "queue_max_wait_s": 30.0}
        )
        built = build_embedding(settings, SystemClock())
        try:
            await built.provider.embed_query("warm up")  # the model is loaded before any timing
            queue = built.serving
            assert isinstance(queue, BoundedEmbedder)  # noqa: S101 - build_embedding wraps it
            runs: list[dict[str, object]] = []
            for variant, provider in (("bare", built.provider), ("queued", queue)):
                for size in sizes:
                    for repeat in range(repeats):
                        await asyncio.sleep(0.5)  # a refused burst can leave one inference running
                        result = await burst(provider, size)
                        runs.append(
                            {
                                "variant": variant,
                                "repeat": repeat + 1,
                                "available_gib": round(resource_guard.available() / 2**30, 2),
                                **result,
                            }
                        )
                        print(json.dumps(runs[-1], ensure_ascii=False), flush=True)
            return {"queue_max_waiting": waiting, "runs": runs, "queue_stats": str(queue.stats())}
        finally:
            await built.aclose()


def _threads() -> int:
    return len(os.listdir("/proc/self/task"))


def _fds() -> int:
    return len(os.listdir("/proc/self/fd"))


async def sustained(
    embed_dir: Path, seconds: float, clients: int, cancel_every: int, waiting: int
) -> dict[str, object]:
    with tempfile.TemporaryDirectory(prefix="rag-queue-") as folder:
        config = Path(folder) / "rag.toml"
        write_config(config, embed_dir, 'mode = "dense"')
        settings = load_settings(config).embedding.model_copy(
            update={"queue_max_waiting": waiting, "queue_max_wait_s": 30.0}
        )
        built = build_embedding(settings, SystemClock())
        try:
            await built.provider.embed_query("warm up")
            queue = built.serving
            assert isinstance(queue, BoundedEmbedder)  # noqa: S101 - build_embedding wraps it
            backend = built.provider._backend  # type: ignore[attr-defined]  # the loaded model
            real = backend.embed
            guard, inside, peak = threading.Lock(), [0], [0]

            def measured(texts: list[str], **kwargs: object) -> list[object]:
                with guard:
                    inside[0] += 1
                    peak[0] = max(peak[0], inside[0])
                try:
                    return list(real(texts, **kwargs))
                finally:
                    with guard:
                        inside[0] -= 1

            backend.embed = measured  # counts the threads that are really inside the model
            rng = random.Random(7)  # noqa: S311 - a repeatable load pattern, not a secret
            outcomes: dict[str, int] = {}
            latencies: list[float] = []
            samples: list[dict[str, float]] = []
            deadline = time.perf_counter() + seconds
            start_fds, start_threads, start_rss = _fds(), _threads(), rss_mib()

            async def client(number: int) -> None:
                count = 0
                while time.perf_counter() < deadline:
                    count += 1
                    text = QUERIES[rng.randrange(len(QUERIES))]
                    cancel = cancel_every > 0 and (count + number) % cancel_every == 0
                    began = time.perf_counter()
                    try:
                        if cancel:
                            await asyncio.wait_for(
                                queue.embed_query(text), rng.uniform(0.002, 0.06)
                            )
                        else:
                            await queue.embed_query(text)
                        outcome = "ok"
                        latencies.append((time.perf_counter() - began) * 1000)
                    except TimeoutError:
                        outcome = "cancelled_by_caller"
                    except RagError as error:
                        reason = error.context.get("reason", "")
                        outcome = f"{error.code.value}:{reason}" if reason else error.code.value
                    outcomes[outcome] = outcomes.get(outcome, 0) + 1
                    # a refused client backs off, as one that reads Retry-After would
                    await asyncio.sleep(0.01 if outcome.startswith("E_") else 0)

            async def sampler() -> None:
                while time.perf_counter() < deadline:
                    samples.append(
                        {
                            "t_s": round(seconds - (deadline - time.perf_counter()), 1),
                            "rss_mib": round(rss_mib(), 1),
                            "threads": _threads(),
                            "fds": _fds(),
                            "waiting": queue.stats().waiting,
                            "available_gib": round(resource_guard.available() / 2**30, 2),
                        }
                    )
                    await asyncio.sleep(5)

            await asyncio.gather(sampler(), *(client(n) for n in range(clients)))
            await asyncio.sleep(1.0)  # a call cancelled at the very end may still be in the model
            latencies.sort()
            stats = queue.stats()
            return {
                "seconds": seconds,
                "clients": clients,
                "cancel_every": cancel_every,
                "queue_max_waiting": waiting,
                "outcomes": outcomes,
                "served_latency_ms": {
                    "p50": round(latencies[len(latencies) // 2], 1),
                    "p95": round(latencies[int(len(latencies) * 0.95)], 1),
                    "max": round(latencies[-1], 1),
                }
                if latencies
                else None,
                "peak_threads_inside_the_model": peak[0],
                "inside_the_model_at_end": inside[0],
                "queue_stats_at_end": {
                    "waiting": stats.waiting,
                    "running": stats.running,
                    "served": stats.served,
                    "refused_full": stats.refused_full,
                    "refused_timeout": stats.refused_timeout,
                },
                "start": {
                    "rss_mib": round(start_rss, 1),
                    "threads": start_threads,
                    "fds": start_fds,
                },
                "end": {"rss_mib": round(rss_mib(), 1), "threads": _threads(), "fds": _fds()},
                "samples": samples,
            }
        finally:
            await built.aclose()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--embed-dir", type=Path, required=True)
    parser.add_argument("--sizes", type=int, nargs="+", default=[3, 12])
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--waiting", type=int, default=8)
    parser.add_argument("--output", type=Path, default=ROOT / "eval_runs/queue_probe.json")
    parser.add_argument("--sustained-s", type=float, default=0.0, help="run the longer load test")
    parser.add_argument("--clients", type=int, default=6)
    parser.add_argument(
        "--cancel-every", type=int, default=5, help="cancel every Nth call (0: never)"
    )
    args = parser.parse_args()
    resource_guard.require(MODEL_GIB, what="queue probe with the E5 model")
    resource_guard.watchdog()
    if args.sustained_s > 0:
        report = asyncio.run(
            sustained(
                args.embed_dir.resolve(),
                args.sustained_s,
                args.clients,
                args.cancel_every,
                args.waiting,
            )
        )
        report["machine"] = resource_guard.snapshot("end")
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, indent=1, ensure_ascii=False), encoding="utf-8")
        print(json.dumps({k: v for k, v in report.items() if k != "samples"}, indent=1))
        print(f"report: {args.output}")
        return
    report = asyncio.run(run(args.embed_dir.resolve(), args.sizes, args.repeats, args.waiting))
    report["machine"] = resource_guard.snapshot("end")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"report: {args.output}")


if __name__ == "__main__":
    main()
