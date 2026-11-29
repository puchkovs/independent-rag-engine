"""Error mapping shared by the chat adapters.

Every failure becomes a ``RagError`` with a stable code, and the split matters to callers: what is
worth retrying (the server is unreachable, restarting or overloaded) is marked retryable, what is
not (a model that is not installed, a rejected request, a runner that ran out of memory) is not,
so a retry never repeats an out-of-memory crash. Response bodies are reduced to a short excerpt and
no header ever reaches an error, so an API key cannot leak through a message.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime

import httpx

from rag_engine.domain import ContextValue, ErrorCode, RagError

NO_KEEPALIVE = httpx.Limits(max_keepalive_connections=0)
"""No connection outlives its request.

A pooled connection belongs to the event loop that opened it. The command line, the evaluation
scripts and the tests call ``asyncio.run`` several times while one client lives, and the container
closes the client in yet another loop; a kept-alive connection of a closed loop then fails the next
call or the close with ``RuntimeError: Event loop is closed``. Closing each connection inside the
request that used it leaves nothing bound to a loop, for the price of a new connection per request
(a handshake, small next to a model's answer time)."""

MAX_WAIT_S = 86_400.0
"""No provider hint is believed beyond a day: a wait of years is a malformed header."""

_EXCERPT = 200
_DURATION = re.compile(r"(\d+(?:\.\d+)?)(ms|h|m|s)")
_UNIT_S = {"ms": 0.001, "s": 1.0, "m": 60.0, "h": 3600.0}
_MEMORY_HINTS = ("out of memory", "unable to allocate", "not enough memory", "requires more")


def excerpt(text: str, secret: str | None = None) -> str:
    flat = " ".join(text.split())
    if secret:
        flat = flat.replace(secret, "***")
    return flat[:_EXCERPT] + ("…" if len(flat) > _EXCERPT else "")


def transport_error(provider: str, exc: httpx.HTTPError) -> RagError:
    """A transport failure. A timeout names its phase: only ``connect`` is known to have sent
    nothing, so only that one is safe for a caller to repeat without risking a second charge."""
    if isinstance(exc, httpx.ConnectTimeout):
        return RagError(
            ErrorCode.E_PROVIDER_TIMEOUT,
            f"{provider} did not accept the connection in time",
            retryable=True,
            context={"phase": "connect"},
        )
    if isinstance(exc, httpx.TimeoutException):
        phase = {httpx.ReadTimeout: "read", httpx.WriteTimeout: "write", httpx.PoolTimeout: "pool"}
        return RagError(
            ErrorCode.E_PROVIDER_TIMEOUT,
            f"{provider} request timed out",
            context={"phase": phase.get(type(exc), "read")},
        )
    return RagError(ErrorCode.E_PROVIDER_UNAVAILABLE, f"{provider} is unreachable")


def _seconds(text: str) -> float | None:
    """``7``, ``2.5``, ``7.66s``, ``2m59.56s``, ``1h2m3s`` or ``120ms`` as seconds."""
    text = text.strip()
    try:
        value = float(text)
    except ValueError:
        parts = _DURATION.findall(text)
        if not parts or "".join(n + u for n, u in parts) != text:
            return None
        value = sum(float(n) * _UNIT_S[u] for n, u in parts)
    return value if value >= 0 else None


def retry_after_s(headers: httpx.Headers, *, now: datetime | None = None) -> float | None:
    """How long the provider says to wait before the next request, or ``None`` when it says nothing.

    ``Retry-After`` (seconds or an HTTP date) wins. Without it the ``x-ratelimit-reset-*``
    headers (Groq, OpenAI style durations) count, but only for a budget that is used up
    (``x-ratelimit-remaining-*`` is ``0``), and every used-up budget has to recover, so the
    longest reset is the answer. The result is bounded by ``MAX_WAIT_S``.
    """
    raw = headers.get("retry-after")
    if raw is not None:
        value = _seconds(raw)
        if value is None:
            try:
                moment = parsedate_to_datetime(raw.strip())
            except (TypeError, ValueError):
                return None
            moment = moment if moment.tzinfo else moment.replace(tzinfo=UTC)
            value = max(0.0, (moment - (now or datetime.now(UTC))).total_seconds())
        return min(value, MAX_WAIT_S)
    waits: list[float] = []
    for kind in ("tokens", "requests"):
        remaining = headers.get(f"x-ratelimit-remaining-{kind}")
        reset = headers.get(f"x-ratelimit-reset-{kind}")
        if remaining is None or reset is None or _seconds(remaining) != 0:
            continue
        value = _seconds(reset)
        if value is not None:
            waits.append(value)
    return min(max(waits), MAX_WAIT_S) if waits else None


def status_error(
    provider: str,
    status: int,
    body: str,
    secret: str | None = None,
    *,
    headers: httpx.Headers | None = None,
) -> RagError:
    """The error for an unsuccessful HTTP status, given a bounded body excerpt (key removed).

    Of the headers only the wait a rate limit asks for is kept (``retry_after_s``); no header text
    ever reaches the error.
    """
    detail = excerpt(body, secret)
    context: dict[str, ContextValue] = {"status": status, "detail": detail}
    if status == 429:
        wait = None if headers is None else retry_after_s(headers)
        if wait is not None:
            context["retry_after_s"] = wait
        return RagError(ErrorCode.E_RATE_LIMITED, f"{provider} rate limit", context=context)
    if _looks_like_memory_failure(detail):
        return RagError(
            ErrorCode.E_RESOURCE_GATE,
            f"{provider} could not load or run the model for lack of memory",
            context=context,
        )
    if status >= 500:
        return RagError(
            ErrorCode.E_PROVIDER_UNAVAILABLE, f"{provider} failed", retryable=True, context=context
        )
    if status in {401, 403}:
        return RagError(
            ErrorCode.E_CONFIG_INVALID, f"{provider} refused the credentials", context=context
        )
    if status == 404:
        return RagError(
            ErrorCode.E_PROVIDER_UNAVAILABLE,
            f"{provider} does not know the model or endpoint",
            retryable=False,
            context=context,
        )
    return RagError(
        ErrorCode.E_PROVIDER_UNAVAILABLE,
        f"{provider} rejected the request",
        retryable=False,
        context=context,
    )


def stream_error(provider: str, message: str, secret: str | None = None) -> RagError:
    """A failure the server reported inside an already started stream: never retried."""
    detail = excerpt(message, secret)
    if _looks_like_memory_failure(detail):
        return RagError(
            ErrorCode.E_RESOURCE_GATE,
            f"{provider} ran out of memory while generating",
            context={"detail": detail},
        )
    return RagError(
        ErrorCode.E_PROVIDER_UNAVAILABLE,
        f"{provider} failed while streaming",
        retryable=False,
        context={"detail": detail},
    )


def invalid_response(provider: str, what: str) -> RagError:
    return RagError(
        ErrorCode.E_PROVIDER_UNAVAILABLE,
        f"{provider} returned an invalid response: {what}",
        retryable=False,
    )


def _looks_like_memory_failure(detail: str) -> bool:
    lowered = detail.lower()
    return any(hint in lowered for hint in _MEMORY_HINTS)
