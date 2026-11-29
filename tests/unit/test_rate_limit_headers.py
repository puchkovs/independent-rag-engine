"""What a 429 says about when to come back: Retry-After and the rate-limit reset headers."""

from __future__ import annotations

from datetime import UTC, datetime

import httpx
import pytest

from rag_engine.domain import ErrorCode
from rag_engine.llm._http import retry_after_s, status_error

pytestmark = pytest.mark.unit

NOW = datetime(2026, 11, 29, 12, 0, 0, tzinfo=UTC)


@pytest.mark.parametrize(
    ("headers", "expected"),
    [
        ({"retry-after": "7"}, 7.0),
        ({"Retry-After": "2.5"}, 2.5),
        ({"retry-after": "Sun, 29 Nov 2026 12:00:09 GMT"}, 9.0),
        ({"retry-after": "Sun, 29 Nov 2026 11:59:00 GMT"}, 0.0),  # a date in the past: no wait
        ({"retry-after": "soon"}, None),
        ({"retry-after": "-3"}, None),
        ({"retry-after": "999999999"}, 86400.0),  # bounded: never a wait of years
        ({}, None),
        # Groq style: only the exhausted budget names the wait
        ({"x-ratelimit-remaining-tokens": "0", "x-ratelimit-reset-tokens": "7.66s"}, 7.66),
        ({"x-ratelimit-remaining-requests": "0", "x-ratelimit-reset-requests": "2m59.56s"}, 179.56),
        ({"x-ratelimit-remaining-tokens": "0", "x-ratelimit-reset-tokens": "1h2m3s"}, 3723.0),
        ({"x-ratelimit-remaining-tokens": "0", "x-ratelimit-reset-tokens": "120ms"}, 0.12),
        (
            {
                "x-ratelimit-remaining-tokens": "0",
                "x-ratelimit-reset-tokens": "5s",
                "x-ratelimit-remaining-requests": "0",
                "x-ratelimit-reset-requests": "9s",
            },
            9.0,  # every exhausted budget has to recover
        ),
        ({"x-ratelimit-remaining-tokens": "812", "x-ratelimit-reset-tokens": "7s"}, None),
        ({"x-ratelimit-remaining-tokens": "0", "x-ratelimit-reset-tokens": "never"}, None),
    ],
)
def test_the_wait_a_provider_asks_for(headers: dict[str, str], expected: float | None) -> None:
    assert retry_after_s(httpx.Headers(headers), now=NOW) == expected


def test_retry_after_wins_over_the_reset_headers() -> None:
    headers = httpx.Headers(
        {
            "retry-after": "3",
            "x-ratelimit-remaining-tokens": "0",
            "x-ratelimit-reset-tokens": "40s",
        }
    )
    assert retry_after_s(headers, now=NOW) == 3.0


def test_a_429_error_carries_the_wait_and_no_header_text() -> None:
    headers = httpx.Headers({"retry-after": "4", "authorization": "Bearer sk-secret-value"})
    error = status_error("openai_compat", 429, "slow down", "sk-secret-value", headers=headers)
    assert error.code is ErrorCode.E_RATE_LIMITED and error.retryable
    assert error.context["retry_after_s"] == 4.0
    assert "sk-secret-value" not in str(error.to_dict())


def test_a_429_without_a_hint_has_no_wait() -> None:
    assert "retry_after_s" not in status_error("p", 429, "slow down").context


def test_other_statuses_carry_no_wait() -> None:
    error = status_error("p", 503, "busy", headers=httpx.Headers({"retry-after": "5"}))
    assert "retry_after_s" not in error.context
