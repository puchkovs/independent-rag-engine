"""Spacing of requests to a rate-limited provider, so a run stays inside the limits it was given.

The limits are the ones of the owner's account (requests and tokens per minute): they are passed
in, never guessed. A request is *reserved* before it is sent with the tokens it may cost (the
prompt plus the answer allowance, the conservative way a provider may count a request it has not
run yet), and *settled* with what it really cost, which frees the unspent part for the next one.
The wait is until enough of the last minute has aged out; a request larger than the whole budget
waits for an empty minute and then goes, so it can never deadlock.
"""

from __future__ import annotations

import asyncio
import time
from collections import deque
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

WINDOW_S = 60.0


@dataclass(slots=True)
class Reservation:
    started: float
    tokens: int

    def settle(self, actual: int) -> None:
        """Replace the reserved cost with the real one."""
        self.tokens = max(0, actual)


class Pacer:
    def __init__(
        self,
        *,
        requests_per_minute: float | None = None,
        tokens_per_minute: float | None = None,
        min_interval_s: float = 0.0,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self._rpm = requests_per_minute
        self._tpm = tokens_per_minute
        self._gap = min_interval_s
        self._clock = clock
        self._sleep = sleep
        self._window: deque[Reservation] = deque()
        self.waited_s = 0.0

    async def reserve(self, tokens: int) -> Reservation:
        """Wait until a request of about ``tokens`` fits the limits, then count it."""
        while (wait := self._wait_for(tokens)) > 0:
            self.waited_s += wait
            await self._sleep(wait)
        reservation = Reservation(self._clock(), tokens)
        self._window.append(reservation)
        return reservation

    def _wait_for(self, tokens: int) -> float:
        now = self._clock()
        while self._window and now - self._window[0].started >= WINDOW_S:
            self._window.popleft()
        if not self._window:
            return 0.0
        wait = max(0.0, self._window[-1].started + self._gap - now)
        spent = sum(item.tokens for item in self._window)
        over_tokens = self._tpm is not None and spent + tokens > self._tpm
        over_requests = self._rpm is not None and len(self._window) + 1 > self._rpm
        if over_tokens or over_requests:
            wait = max(wait, self._window[0].started + WINDOW_S - now + 0.01)
        return wait
