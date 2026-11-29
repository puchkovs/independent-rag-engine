"""The memory rules of the evaluation scripts that load a model, in one place.

This machine is small and shared. A script that loads a model refuses to start unless the kernel
reports enough memory available for the model plus the 1 GiB of headroom used everywhere else, and
a watchdog stops it if free memory falls dangerously low while it runs. Nothing here frees memory
or touches another process: a refusal is a result, reported with exit code 3.
"""

from __future__ import annotations

import json
import os
import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path

GIB = 1024**3
HEADROOM_GIB = 1.0
STOP_BELOW_GIB = 0.45


def available() -> int:
    for line in Path("/proc/meminfo").read_text().splitlines():
        if line.startswith("MemAvailable:"):
            return int(line.split()[1]) * 1024
    return 0


def require(model_gib: float, *, what: str) -> None:
    """Exit with code 3 and a report unless ``model_gib`` plus the headroom is available."""
    needed = model_gib + HEADROOM_GIB
    if available() < needed * GIB:
        print(
            json.dumps(
                {
                    "result": "refused_by_resource_gate",
                    "what": what,
                    "available_gib": round(available() / GIB, 2),
                    "needed_gib": round(needed, 2),
                }
            )
        )
        sys.exit(3)


def watchdog(on_trip: Callable[[], None] | None = None) -> None:
    """Stop this process if free memory falls under ``STOP_BELOW_GIB`` (checked twice a second).

    ``on_trip`` runs first, so a script that started child processes can stop them too.
    """

    def watch() -> None:
        while True:
            if available() < STOP_BELOW_GIB * GIB:
                sys.stderr.write("memory watchdog: free memory is too low, stopping\n")
                if on_trip is not None:
                    on_trip()
                os._exit(7)
            time.sleep(0.5)

    threading.Thread(target=watch, daemon=True).start()


def _status(name: str) -> int:
    for line in Path("/proc/self/status").read_text().splitlines():
        if line.startswith(name + ":"):
            return int(line.split()[1])
    return 0


def _swap_used_kib() -> int:
    total = free = 0
    for line in Path("/proc/meminfo").read_text().splitlines():
        if line.startswith("SwapTotal:"):
            total = int(line.split()[1])
        elif line.startswith("SwapFree:"):
            free = int(line.split()[1])
    return max(0, total - free)


def snapshot(stage: str) -> dict[str, int | float | str]:
    """What this process and the machine hold right now: the numbers a memory stop is read from."""
    return {
        "stage": stage,
        "rss_mib": _status("VmRSS") // 1024,
        "mem_available_mib": available() // (1024 * 1024),
        "swap_used_mib": _swap_used_kib() // 1024,
        "fds": len(os.listdir("/proc/self/fd")),
        "threads": _status("Threads"),
    }


class Tracker:
    """Remembers the lowest free memory and the highest resident set seen between two snapshots,
    so a dip that came and went inside one stage is still in the report."""

    def __init__(self, available: Callable[[], int] = available) -> None:
        self._available = available
        self._min_available: int | None = None
        self._peak_rss: int | None = None

    def poll(self) -> None:
        free = self._available() // (1024 * 1024)
        rss = _status("VmRSS") // 1024
        self._min_available = (
            free if self._min_available is None else min(self._min_available, free)
        )
        self._peak_rss = rss if self._peak_rss is None else max(self._peak_rss, rss)

    def take(self) -> dict[str, int | None]:
        window = {
            "window_min_available_mib": self._min_available,
            "window_peak_rss_mib": self._peak_rss,
        }
        self._min_available = self._peak_rss = None
        return window

    def start(self, every_s: float = 0.5) -> None:
        def watch() -> None:
            while True:
                self.poll()
                time.sleep(every_s)

        threading.Thread(target=watch, daemon=True).start()
