"""How an overloaded embedding queue looks to an HTTP client: a retryable 503 that says when."""

from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from rag_engine.api.problems import install
from rag_engine.domain import ErrorCode, RagError

pytestmark = pytest.mark.api


def client_raising(error: RagError) -> TestClient:
    app = FastAPI()
    install(app)

    @app.get("/boom")
    def boom() -> None:
        raise error

    return TestClient(app, raise_server_exceptions=False)


@pytest.mark.parametrize("reason", ["queue_full", "queue_timeout"])
def test_a_refused_embedding_queue_is_a_retryable_503_with_retry_after(reason: str) -> None:
    error = RagError(
        ErrorCode.E_RESOURCE_GATE,
        "the embedding queue is full; retry shortly",
        retryable=True,
        context={"reason": reason},
    )
    response = client_raising(error).get("/boom")
    body = response.json()
    assert response.status_code == 503
    assert response.headers["Retry-After"] == "1"
    assert body["code"] == "E_RESOURCE_GATE" and body["retryable"] is True
    assert body["context"]["reason"] == reason


def test_a_gate_refusal_that_is_not_retryable_carries_no_retry_after() -> None:
    """The provider-level guard (a model that cannot serve this call at all) stays as it was."""
    response = client_raising(RagError(ErrorCode.E_RESOURCE_GATE, "input too long")).get("/boom")
    assert response.status_code == 503
    assert "Retry-After" not in response.headers and response.json()["retryable"] is False
