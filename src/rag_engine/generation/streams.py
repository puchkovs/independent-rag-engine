"""Closing an asynchronous stream deterministically.

A stream that is left before its end is closed by the garbage collector, which schedules the close
as a task of whatever loop is running then, and ``asyncio.run`` cancels such a task at its end. The
provider's connection is then never closed in its own loop. Every consumer that may leave a stream
early closes it explicitly, here, and every layer that wraps a stream closes the one it wraps.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager


@asynccontextmanager
async def closing[T](stream: AsyncIterator[T]) -> AsyncIterator[AsyncIterator[T]]:
    """Yield ``stream`` and close it on the way out (an iterator without ``aclose`` is left)."""
    try:
        yield stream
    finally:
        aclose = getattr(stream, "aclose", None)
        if aclose is not None:
            await aclose()
