"""Offline, CPU-only ONNX embeddings through the optional FastEmbed extra."""

from __future__ import annotations

import asyncio
import gc
import hashlib
import importlib
import threading
import time
from collections.abc import Callable, Iterable, Sequence
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path
from typing import Protocol, cast

import numpy as np

from rag_engine.domain import EmbeddingModel, EmbeddingModelId, ErrorCode, RagError
from rag_engine.ports.embedding import Vectors


class _Backend(Protocol):
    def embed(
        self, documents: Sequence[str], *, batch_size: int, parallel: int | None
    ) -> Iterable[np.ndarray]: ...


def model_directory_digest(directory: Path) -> str:
    """Fingerprint every local model file, including tokenizer and ONNX weights."""
    if not directory.is_dir() or directory.is_symlink():
        raise RagError(ErrorCode.E_CONFIG_INVALID, "ONNX model directory is unavailable")
    files = sorted(path for path in directory.rglob("*") if path.is_file())
    if not files or any(path.is_symlink() for path in directory.rglob("*")):
        raise RagError(ErrorCode.E_CONFIG_INVALID, "ONNX model files are missing or linked")
    digest = hashlib.sha256()
    for path in files:
        name = path.relative_to(directory).as_posix().encode("utf-8")
        digest.update(len(name).to_bytes(4, "big"))
        digest.update(name)
        digest.update(path.stat().st_size.to_bytes(8, "big"))
        with path.open("rb") as stream:
            for block in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(block)
    return digest.hexdigest()


def exact_token_counter(model_dir: Path) -> Callable[[str], int]:
    """Count tokens as the model sees them: special tokens included, nothing truncated.

    The generic ``HfTokenCounter`` leaves special tokens out; an input that fits by that count
    can still exceed the model window once ``<s>`` and ``</s>`` are added, and the inference
    library would then cut it silently.
    """
    try:
        tokenizers = importlib.import_module("tokenizers")
    except ImportError as exc:
        raise RagError(
            ErrorCode.E_CONFIG_INVALID, "the onnx extra is required for this provider"
        ) from exc
    try:
        tokenizer = tokenizers.Tokenizer.from_file(str(model_dir / "tokenizer.json"))
    except Exception as exc:  # the library raises a bare Exception for unreadable files
        raise RagError(
            ErrorCode.E_CONFIG_INVALID, "the ONNX model has no readable tokenizer.json"
        ) from exc
    tokenizer.no_truncation()
    tokenizer.no_padding()

    def count(text: str) -> int:
        return len(tokenizer.encode(text).ids)

    return count


def _load_backend(model: EmbeddingModel, model_dir: Path, threads: int) -> _Backend:
    """Build the FastEmbed model from the pinned local directory (nothing is downloaded)."""
    try:
        fastembed = importlib.import_module("fastembed")
    except ImportError as exc:
        raise RagError(
            ErrorCode.E_CONFIG_INVALID, "the onnx extra is required for this provider"
        ) from exc
    try:
        if model.name == "intfloat/multilingual-e5-small":
            if (
                model.dimension != 384
                or model.max_input_tokens > 512
                or model.query_prefix != "query: "
                or model.document_prefix != "passage: "
            ):
                raise RagError(
                    ErrorCode.E_CONFIG_INVALID,
                    "E5-small requires 384 dimensions, 512 tokens, and E5 prefixes",
                )
            supported = fastembed.TextEmbedding.list_supported_models()
            if not any(item["model"] == model.name for item in supported):
                metadata = importlib.import_module("fastembed.common.model_description")
                fastembed.TextEmbedding.add_custom_model(
                    model=model.name,
                    pooling=metadata.PoolingType.MEAN,
                    normalization=True,
                    sources=metadata.ModelSource(hf=model.name),
                    dim=384,
                    model_file="onnx/model.onnx",
                    license="mit",
                )
        return cast(
            _Backend,
            fastembed.TextEmbedding(
                model_name=model.name,
                specific_model_path=str(model_dir.resolve()),
                local_files_only=True,
                threads=threads,
                providers=["CPUExecutionProvider"],
            ),
        )
    except (OSError, ValueError, RuntimeError) as exc:
        raise RagError(
            ErrorCode.E_PROVIDER_UNAVAILABLE,
            "the local ONNX model could not be loaded",
            retryable=False,
            context={"error_type": type(exc).__name__},
        ) from exc


class OnnxEmbedder:
    """Load only explicitly provisioned local files; never download a model on use."""

    def __init__(
        self,
        model: EmbeddingModel,
        model_dir: Path,
        *,
        threads: int = 1,
        backend: _Backend | None = None,
        token_counter: Callable[[str], int] | None = None,
    ) -> None:
        if model.provider != "onnx" or not model.normalized or threads < 1:
            raise RagError(ErrorCode.E_CONFIG_INVALID, "invalid ONNX embedding configuration")
        if model_directory_digest(model_dir) != model.revision:
            raise RagError(ErrorCode.E_EMBED_MODEL_MISMATCH, "ONNX model files changed")
        self._model = model
        self._model_dir = model_dir
        self._threads = threads
        self._reloadable = backend is None  # an injected backend cannot be rebuilt
        self._load_lock = threading.Lock()
        if backend is None:
            token_counter = token_counter or exact_token_counter(model_dir)
            backend = _load_backend(model, model_dir, threads)
        self._backend: _Backend | None = backend
        self._token_counter = token_counter
        if model_directory_digest(model_dir) != model.revision:
            raise RagError(ErrorCode.E_EMBED_MODEL_MISMATCH, "ONNX model files changed during load")
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="rag-onnx")
        self._active: Future[Vectors] | None = None

    @property
    def model_id(self) -> EmbeddingModelId:
        return self._model.id

    @property
    def dimension(self) -> int:
        return self._model.dimension

    @property
    def max_input_tokens(self) -> int:
        return self._model.max_input_tokens

    async def embed_documents(self, texts: Sequence[str]) -> Vectors:
        if not texts:
            return np.zeros((0, self.dimension), dtype=np.float32)
        if self._active is not None and not self._active.done():
            raise RagError(ErrorCode.E_RESOURCE_GATE, "previous ONNX inference is still running")
        self._active = self._executor.submit(self._infer, list(texts))
        try:
            vectors = await asyncio.wrap_future(self._active)
        except (OSError, ValueError, RuntimeError) as exc:
            raise RagError(
                ErrorCode.E_PROVIDER_UNAVAILABLE,
                "ONNX inference failed",
                retryable=False,
                context={"error_type": type(exc).__name__},
            ) from exc
        if vectors.shape != (len(texts), self.dimension) or not bool(np.isfinite(vectors).all()):
            raise RagError(ErrorCode.E_EMBED_DIM_MISMATCH, "ONNX returned invalid vectors")
        norms = np.linalg.norm(vectors, axis=1)
        if not bool(np.isfinite(norms).all()) or bool((norms == 0).any()):
            raise RagError(ErrorCode.E_EMBED_DIM_MISMATCH, "ONNX returned zero vectors")
        return np.asarray(vectors / norms[:, None], dtype=np.float32)

    def _infer(self, texts: list[str]) -> Vectors:
        if self._token_counter is not None:
            for text in texts:
                tokens = self._token_counter(text)
                if tokens > self._model.max_input_tokens:
                    raise RagError(
                        ErrorCode.E_RESOURCE_GATE,
                        "embedding input exceeds the model token limit",
                        context={"tokens": tokens, "limit": self._model.max_input_tokens},
                    )
        backend = self._ensure_backend()
        rows = list(backend.embed(texts, batch_size=len(texts), parallel=None))
        return np.asarray(rows, dtype=np.float32)

    async def embed_query(self, text: str) -> Vectors:
        return await self.embed_documents([text])

    async def wait_idle(self, timeout_s: float | None = None) -> bool:
        """Wait until no inference runs in the model; ``False`` if ``timeout_s`` ran out first.

        A caller that was cancelled, or whose event loop ended, cannot stop the inference it
        started: the worker thread stays inside the model until it is done. A queue in front of
        this adapter calls this before it starts the next inference, so that one never overlaps it.
        Running out of time only reports it: the caller must then refuse, never start another
        inference, because the first one has not physically ended.
        """
        deadline = None if timeout_s is None else time.monotonic() + timeout_s
        while (active := self._active) is not None and not active.done():
            if deadline is not None and time.monotonic() >= deadline:
                return False
            await asyncio.sleep(0.005)
        return True

    def close(self) -> None:
        """End of use: stop the worker and drop the model, so a scope that ends gives its memory
        back instead of leaving a resident session behind for the next scope to add to."""
        self._executor.shutdown(wait=False, cancel_futures=True)
        self.release()

    def _ensure_backend(self) -> _Backend:
        """The loaded model; after ``release`` it is built again, from files whose fingerprint is
        checked again. Runs on the inference thread, so a reload never blocks the event loop."""
        with self._load_lock:
            if self._backend is None:
                if not self._reloadable:
                    raise RagError(
                        ErrorCode.E_RESOURCE_GATE, "an injected ONNX backend was released"
                    )
                if model_directory_digest(self._model_dir) != self._model.revision:
                    raise RagError(ErrorCode.E_EMBED_MODEL_MISMATCH, "ONNX model files changed")
                self._backend = _load_backend(self._model, self._model_dir, self._threads)
            return self._backend

    def release(self) -> None:
        """Drop the loaded model so its memory can be returned; the next use loads it again.

        For a process that is about to hand the machine to a local generator between two
        retrievals. A long-running service that keeps its models resident never calls this.
        """
        with self._load_lock:
            self._backend = None
        gc.collect()
