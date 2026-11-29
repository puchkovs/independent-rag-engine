"""Releasing an in-process model frees its memory and never breaks the next request.

``release()`` is what a one-shot command does between retrieval and a local model's answer. It used
to be terminal ("any later use is refused"), so a process that answered more than one question with
release enabled answered the first and failed every retrieval after it with ``E_RESOURCE_GATE``:
seen in a real run of the end-to-end check, whose pipeline was reused for several questions. A
released model now loads again on its next use, from the same pinned files, and loads them only
after the fingerprint is checked again.
"""

from __future__ import annotations

import asyncio
import sys
from collections.abc import Iterable, Sequence
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any

import numpy as np
import pytest

from rag_engine.domain import ErrorCode, RagError
from rag_engine.embedding.cross_encoder import OnnxCrossEncoder
from rag_engine.embedding.onnx import OnnxEmbedder, model_directory_digest
from rag_engine.ports import Candidate, RerankBudget
from tests.contract.test_onnx_embedder import local_model

pytestmark = pytest.mark.contract


class FakeBackend:
    """Stands in for FastEmbed's model; ``loaded`` counts how often one was built."""

    loaded = 0

    def __init__(self, **_: Any) -> None:
        type(self).loaded += 1

    def embed(
        self, documents: Sequence[str], *, batch_size: int, parallel: int | None
    ) -> Iterable[np.ndarray]:
        for _ in documents:
            yield np.array([2.0, 0.0, 0.0, 0.0], dtype=np.float32)

    def rerank(self, query: str, documents: Iterable[str], batch_size: int) -> Iterable[float]:
        return [float(len(d)) for d in documents]


@pytest.fixture
def fake_fastembed(monkeypatch: pytest.MonkeyPatch) -> type[FakeBackend]:
    FakeBackend.loaded = 0
    embed = ModuleType("fastembed")
    embed.TextEmbedding = FakeBackend  # type: ignore[attr-defined]
    rerank = ModuleType("fastembed.rerank.cross_encoder")
    rerank.TextCrossEncoder = FakeBackend  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "fastembed", embed)
    monkeypatch.setitem(sys.modules, "fastembed.rerank", ModuleType("fastembed.rerank"))
    monkeypatch.setitem(sys.modules, "fastembed.rerank.cross_encoder", rerank)
    return FakeBackend


def embedder(tmp_path: Path) -> tuple[OnnxEmbedder, Path]:
    model, directory = local_model(tmp_path)
    return OnnxEmbedder(model, directory, token_counter=lambda _text: 1), directory


def test_a_released_embedder_loads_again_on_its_next_use(
    tmp_path: Path, fake_fastembed: type[FakeBackend]
) -> None:
    provider, _ = embedder(tmp_path)
    first = asyncio.run(provider.embed_query("one"))
    provider.release()
    second = asyncio.run(provider.embed_query("two"))  # used to raise E_RESOURCE_GATE
    assert fake_fastembed.loaded == 2
    assert np.allclose(first, second)
    provider.release()
    provider.release()  # releasing twice is harmless
    assert asyncio.run(provider.embed_query("three")).shape == (1, 4)
    assert fake_fastembed.loaded == 3


def test_a_reload_checks_the_pinned_fingerprint_again(
    tmp_path: Path, fake_fastembed: type[FakeBackend]
) -> None:
    provider, directory = embedder(tmp_path)
    asyncio.run(provider.embed_query("one"))
    provider.release()
    (directory / "model.onnx").write_bytes(b"another model")
    assert model_directory_digest(directory) != provider._model.revision
    with pytest.raises(RagError) as info:
        asyncio.run(provider.embed_query("two"))
    assert info.value.code is ErrorCode.E_EMBED_MODEL_MISMATCH
    assert fake_fastembed.loaded == 1  # the changed files were never loaded


def test_the_reload_does_not_run_on_the_event_loop_thread(
    tmp_path: Path, fake_fastembed: type[FakeBackend], monkeypatch: pytest.MonkeyPatch
) -> None:
    import threading

    provider, _ = embedder(tmp_path)
    asyncio.run(provider.embed_query("one"))
    provider.release()
    threads: list[str] = []

    class Spy(FakeBackend):
        def __init__(self, **kwargs: Any) -> None:
            threads.append(threading.current_thread().name)
            super().__init__(**kwargs)

    monkeypatch.setattr(sys.modules["fastembed"], "TextEmbedding", Spy)
    asyncio.run(provider.embed_query("two"))
    assert threads and threads[0].startswith("rag-onnx")  # the worker, not the loop's thread


def test_a_released_cross_encoder_loads_again_on_its_next_use(
    tmp_path: Path, fake_fastembed: type[FakeBackend]
) -> None:
    _, directory = local_model(tmp_path)
    revision = model_directory_digest(directory)
    encoder = OnnxCrossEncoder("test/rerank", directory, revision, pair_counter=lambda _q, _t: 5)
    pool = [Candidate(SimpleNamespace(chunk_id="a"), "short", 1.0)]  # type: ignore[arg-type]
    pool.append(Candidate(SimpleNamespace(chunk_id="b"), "a longer passage", 1.0))  # type: ignore[arg-type]
    first = encoder.rerank("q", pool, RerankBudget())
    encoder.release()
    second = encoder.rerank("q", pool, RerankBudget())  # used to raise E_RESOURCE_GATE
    assert [r.score for r in first] == [r.score for r in second]
    assert fake_fastembed.loaded == 2


def test_a_pipeline_that_releases_its_models_answers_every_question(
    tmp_path: Path, fake_fastembed: type[FakeBackend]
) -> None:
    """The reported failure: the first answer succeeded, every retrieval after it was refused."""
    from rag_engine.chunking.tokens import HeuristicTokenCounter
    from rag_engine.domain import RetrievalMode
    from rag_engine.retrieval.query import QueryProcessor
    from rag_engine.retrieval.service import IndexSnapshot, RetrievalService
    from rag_engine.storage.vector_flat import FlatVectorIndex
    from rag_engine.testing import Reply
    from tests.pipeline_support import ANSWER, QUESTION, query, rig
    from tests.unit.test_search_service import CORPUS, Lookups, WordIndex, cid

    provider, _ = embedder(tmp_path)
    vectors = FlatVectorIndex(provider.model_id, provider.dimension)
    matrix = asyncio.run(provider.embed_documents([text for _, text in CORPUS.values()]))
    vectors.upsert([cid(o) for o in CORPUS], matrix)
    lookups = Lookups()
    service = RetrievalService(
        embedder=provider, query_prefix="", vectors=vectors, lexical=WordIndex(),
        filters=lookups, catalog=lookups,
        queries=QueryProcessor(HeuristicTokenCounter(), max_tokens=64),
        snapshot=lambda: IndexSnapshot(generation=3, model_id=provider.model_id),
        rerank=None, content=lookups,
    )  # fmt: skip
    pipeline = rig(Reply(ANSWER), Reply(ANSWER), Reply(ANSWER), service=service,
                   release=provider.release).pipeline  # fmt: skip
    for _ in range(3):
        answer = asyncio.run(pipeline.ask(query(QUESTION, RetrievalMode.DENSE)))
        assert answer.status.value == "answered", answer.error
    assert fake_fastembed.loaded == 3  # at start, then again after the 1st and the 2nd release


# ------------------------------------------------- leaving a scope returns the model's memory


def test_closing_an_embedder_drops_the_model_it_holds(
    tmp_path: Path, fake_fastembed: type[FakeBackend]
) -> None:
    import gc
    import weakref

    provider, _ = embedder(tmp_path)
    asyncio.run(provider.embed_query("one"))
    backend = weakref.ref(provider._backend)
    provider.close()
    gc.collect()
    assert backend() is None  # the end of a scope used to leave the session resident


def test_closing_a_cross_encoder_drops_the_model_it_holds(
    tmp_path: Path, fake_fastembed: type[FakeBackend]
) -> None:
    import gc
    import weakref

    _, directory = local_model(tmp_path)
    revision = model_directory_digest(directory)
    encoder = OnnxCrossEncoder("test/rerank", directory, revision, pair_counter=lambda _q, _t: 5)
    pool = [Candidate(SimpleNamespace(chunk_id="a"), "short", 1.0)]  # type: ignore[arg-type]
    pool.append(Candidate(SimpleNamespace(chunk_id="b"), "a longer passage", 1.0))  # type: ignore[arg-type]
    encoder.rerank("q", pool, RerankBudget())
    backend = weakref.ref(encoder._backend)
    encoder.close()
    gc.collect()
    assert backend() is None


def test_closing_a_rerank_stage_releases_its_model() -> None:
    from rag_engine.retrieval.rerank import RerankStage

    class Spy:
        released = 0

        def rerank(self, *_: Any) -> Sequence[Any]:
            return []

        def release(self) -> None:
            type(self).released += 1

    stage = RerankStage(Spy(), RerankBudget(pool_size=5, timeout_s=1.0))
    stage.close()
    assert Spy.released == 1


def test_closing_the_built_embedding_releases_and_trims(
    tmp_path: Path, fake_fastembed: type[FakeBackend], monkeypatch: pytest.MonkeyPatch
) -> None:
    from rag_engine import container

    trimmed: list[int] = []

    def count() -> bool:
        trimmed.append(1)
        return True

    monkeypatch.setattr(container, "trim_heap", count)
    provider, _ = embedder(tmp_path)
    asyncio.run(provider.embed_query("one"))
    built = container.BuiltEmbedding(provider._model, provider)
    asyncio.run(built.aclose())
    assert provider._backend is None and trimmed == [1]
