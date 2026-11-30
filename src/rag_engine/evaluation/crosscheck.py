"""Cross-dataset checks of the evaluation questions: repeats, conflicting labels and leakage.

``question_audit`` judges each question against its own corpus. This module looks *between*
questions: the same question asked twice, two near-identical questions with opposite labels, and
the same fact (a gold anchor or a corpus document) appearing in sets that must stay apart, such as
a development split and a split that has already been read. It reads records and decides nothing:
it never edits a dataset and never marks a question reviewed.
"""

from __future__ import annotations

import re
import unicodedata
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from itertools import combinations

from rag_engine.evaluation.dataset import Dataset, Question

NEAR_TOKENS = 0.70
"""Jaccard similarity of the content words at or above which two questions count as near copies."""
NEAR_CHARS = 0.80
"""The same on character trigrams, which also catches inflected and re-ordered wording."""
SAME_DOCUMENT = 0.90
"""Shingle similarity at or above which two corpus documents are the same text."""
_MIN_WORDS = 4

_WORD = re.compile(r"[^\W_]+", re.UNICODE)


@dataclass(frozen=True, slots=True)
class Item:
    """One question with where it lives: ``dataset`` is ``name@vN``, ``part`` its split."""

    dataset: str
    part: str
    question: Question

    @property
    def key(self) -> str:
        return f"{self.dataset}:{self.question.id}"


@dataclass(frozen=True, slots=True)
class Finding:
    kind: str
    severity: str  # "problem" needs a decision, "note" is information
    items: tuple[str, ...]
    detail: str

    def as_dict(self) -> dict[str, object]:
        return {
            "kind": self.kind,
            "severity": self.severity,
            "items": list(self.items),
            "detail": self.detail,
        }


def fold(text: str) -> str:
    return " ".join(unicodedata.normalize("NFC", text).casefold().split())


def _words(text: str) -> frozenset[str]:
    return frozenset(w for w in _WORD.findall(fold(text)) if len(w) > 2)


def _trigrams(text: str) -> frozenset[str]:
    flat = "".join(_WORD.findall(fold(text)))
    return frozenset(flat[i : i + 3] for i in range(len(flat) - 2))


def jaccard(a: frozenset[str], b: frozenset[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def items_of(datasets: Sequence[Dataset]) -> list[Item]:
    return [Item(d.identifier, q.split, q) for d in datasets for q in d.questions]


def question_repeats(items: Sequence[Item]) -> list[Finding]:
    """Exact repeats (after case and spacing) and near copies; opposite labels are a problem."""
    findings: list[Finding] = []
    words = [_words(i.question.question) for i in items]
    grams = [_trigrams(i.question.question) for i in items]
    folded = [fold(i.question.question) for i in items]
    for a, b in combinations(range(len(items)), 2):
        first, second = items[a], items[b]
        exact = folded[a] == folded[b]
        w, g = jaccard(words[a], words[b]), jaccard(grams[a], grams[b])
        enough = len(words[a]) >= _MIN_WORDS and len(words[b]) >= _MIN_WORDS
        if not (exact or (enough and w >= NEAR_TOKENS) or g >= NEAR_CHARS):
            continue
        opposite = first.question.answerable != second.question.answerable
        split_apart = (first.dataset, first.part) != (second.dataset, second.part)
        kind = "conflicting_labels" if opposite else "exact_repeat" if exact else "near_repeat"
        findings.append(
            Finding(
                kind,
                "problem" if opposite or split_apart else "note",
                (first.key, second.key),
                f"words {w:.2f}, trigrams {g:.2f}; "
                f"{first.dataset}/{first.part} vs {second.dataset}/{second.part}"
                + ("; the answerable labels differ" if opposite else ""),
            )
        )
    return findings


def anchor_leakage(items: Sequence[Item]) -> list[Finding]:
    """The same gold fact (document + quote) serving questions in different splits or datasets."""
    where: dict[tuple[str, str], list[Item]] = defaultdict(list)
    for item in items:
        for ref in item.question.gold:
            where[(ref.doc, fold(ref.anchor))].append(item)
    findings: list[Finding] = []
    for (doc, anchor), users in where.items():
        parts = {(u.dataset, u.part) for u in users}
        if len(parts) < 2:
            continue
        kind = (
            "anchor_across_datasets"
            if len({u.dataset for u in users}) > 1
            else "anchor_across_splits"
        )
        findings.append(
            Finding(
                kind,
                "problem",
                tuple(sorted({u.key for u in users})),
                f"{doc}: «{anchor[:80]}» is evidence in {sorted(f'{d}/{p}' for d, p in parts)}",
            )
        )
    return findings


def corpus_overlap(corpora: Mapping[str, Mapping[str, str]]) -> list[Finding]:
    """Documents that are the same text in two corpora serving different datasets."""
    shingles: dict[tuple[str, str], frozenset[str]] = {}
    for corpus, docs in corpora.items():
        for name, text in docs.items():
            tokens = fold(text).split()
            shingles[(corpus, name)] = frozenset(
                " ".join(tokens[i : i + 5]) for i in range(max(0, len(tokens) - 4))
            )
    findings: list[Finding] = []
    for (c1, d1), (c2, d2) in combinations(sorted(shingles), 2):
        if c1 == c2:
            continue
        similarity = jaccard(shingles[(c1, d1)], shingles[(c2, d2)])
        if similarity >= SAME_DOCUMENT:
            findings.append(
                Finding(
                    "document_in_two_corpora",
                    "note",
                    (f"{c1}/{d1}", f"{c2}/{d2}"),
                    f"shingle similarity {similarity:.2f}",
                )
            )
    return findings


def role_counts(items: Sequence[Item]) -> dict[str, dict[str, int]]:
    """Per ``dataset/part``: how many questions and how many unanswerable ones."""
    out: dict[str, dict[str, int]] = {}
    for item in items:
        slot = out.setdefault(f"{item.dataset}/{item.part}", {"questions": 0, "unanswerable": 0})
        slot["questions"] += 1
        slot["unanswerable"] += 0 if item.question.answerable else 1
    return out
