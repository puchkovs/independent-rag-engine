"""A report of the live check that is on disk after every case, whatever happens next.

The file is rewritten atomically (a temporary file in the same folder, synced, then renamed over
the old one), so a reader never sees half a report and a crash during a write keeps the previous
one. Every case ends as one of four outcomes, kept apart on purpose:

* ``PASS``: what was checked held;
* ``FAIL``: the product did the wrong thing;
* ``BLOCKED``: the case could not be judged because something outside the product stopped it (a
  provider's rate limit, a refused resource gate, an earlier case it depends on);
* ``INTERRUPTED``: the run was stopped while the case was running (memory watchdog, a signal).

A run passes only if it ran to the end and every case passed. The key and authorization headers are
removed from the text before it is written.
"""

from __future__ import annotations

import json
import os
import re
import tempfile
import threading
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path
from typing import Any


class Outcome(StrEnum):
    PASS = "PASS"  # noqa: S105 - an outcome, not a password
    FAIL = "FAIL"
    BLOCKED = "BLOCKED"
    INTERRUPTED = "INTERRUPTED"


@dataclass
class Case:
    name: str
    outcome: Outcome
    detail: str = ""


_BEARER = re.compile(r"(?i)\b(bearer|basic)\s+[^\s\"',;]+")
_AUTH = re.compile(r"(?i)(authorization|x-api-key|api-key)(\"?\s*[:=]\s*\"?)[^\s\"',;]+")


class DurableReport:
    def __init__(self, path: Path | None, header: dict[str, Any], secret: str) -> None:
        self._path = path
        self._header = header
        self._secret = secret
        self._lock = threading.RLock()
        self.cases: list[Case] = []
        self.questions: list[dict[str, Any]] = []
        self.resources: list[dict[str, Any]] = []
        self.numbers: dict[str, Any] = {}
        self.failure: dict[str, str] | None = None
        self.state = "running"
        self._current: str | None = None
        self.save()

    # ------------------------------------------------------------------- recording

    def begin(self, name: str) -> None:
        """A case is starting; a stop from now on is recorded against it."""
        with self._lock:
            self._current = name
            self.save()

    def done(self) -> None:
        """The running case ended without a case entry of its own (a question: it has a line)."""
        with self._lock:
            self._current = None

    def add(self, name: str, outcome: Outcome | bool, detail: str = "") -> None:
        if isinstance(outcome, bool):
            outcome = Outcome.PASS if outcome else Outcome.FAIL
        with self._lock:
            self.cases.append(Case(name, outcome, detail))
            if self._current == name:
                self._current = None
            self.save()

    def question(self, line: dict[str, Any]) -> None:
        with self._lock:
            self.questions.append(line)
            self.save()

    def sample(self, line: dict[str, Any]) -> None:
        with self._lock:
            self.resources.append(line)
            self.save()

    def fail_run(self, kind: str, message: str) -> None:
        """The run ended by an exception: written down, never swallowed."""
        with self._lock:
            self.failure = {"type": kind, "message": message}
            self.state = "failed"
            self.save()

    def interrupt(self, reason: str) -> None:
        """The run is being stopped (watchdog, signal). Safe to call from another thread."""
        with self._lock:
            name = self._current or "between cases"
            self.cases.append(Case(name, Outcome.INTERRUPTED, reason))
            self._current = None
            self.failure = {"type": "Interrupted", "message": reason}
            self.state = "interrupted"
            self.save()

    def finish(self) -> None:
        with self._lock:
            if self.state == "running":
                self.state = "completed"
            self.save()

    # ------------------------------------------------------------------- the file

    @property
    def passed(self) -> bool:
        return self.state == "completed" and all(c.outcome is Outcome.PASS for c in self.cases)

    def to_dict(self) -> dict[str, Any]:
        counts = {o.value: sum(c.outcome is o for c in self.cases) for o in Outcome}
        return {
            **self._header,
            "updated_at": datetime.now(UTC).isoformat(timespec="seconds"),
            "state": self.state,
            "all_passed": self.passed,
            "counts": counts,
            "question_counts": {
                o.value: sum(q.get("outcome") == o.value for q in self.questions) for o in Outcome
            },
            "failure": self.failure,
            "cases": [{**asdict(c), "outcome": c.outcome.value} for c in self.cases],
            "numbers": self.numbers,
            "questions": self.questions,
            "resources": self.resources,
        }

    def text(self) -> str:
        return redact(json.dumps(self.to_dict(), indent=2, ensure_ascii=False), self._secret)

    def save(self) -> None:
        if self._path is None:
            return
        with self._lock:
            body = self.text() + "\n"
            self._path.parent.mkdir(parents=True, exist_ok=True)
            handle, name = tempfile.mkstemp(prefix=".report-", suffix=".tmp", dir=self._path.parent)
            try:
                with os.fdopen(handle, "w", encoding="utf-8") as out:
                    out.write(body)
                    out.flush()
                    os.fsync(out.fileno())
                os.replace(name, self._path)
            finally:
                if os.path.exists(name):
                    os.unlink(name)


def redact(text: str, secret: str) -> str:
    """The key, bearer tokens and authorization header values replaced by ``[redacted]``."""
    if secret:
        text = text.replace(secret, "[redacted]")
    text = _BEARER.sub(lambda m: f"{m.group(1)} [redacted]", text)
    return _AUTH.sub(lambda m: f"{m.group(1)}{m.group(2)}[redacted]", text)
