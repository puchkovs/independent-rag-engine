"""Checks between evaluation datasets: repeats, conflicts, leaked evidence, copied corpora."""

from __future__ import annotations

import pytest

from rag_engine.evaluation.crosscheck import (
    Item,
    anchor_leakage,
    corpus_overlap,
    question_repeats,
    role_counts,
)
from rag_engine.evaluation.dataset import GoldRef, Provenance, Question, Review

pytestmark = pytest.mark.unit


def question(
    identifier: str,
    text: str,
    *,
    answerable: bool = True,
    anchor: str | None = "opens at 08:00",
    doc: str = "cafeteria.md",
) -> Question:
    return Question(
        id=identifier,
        split="dev",
        type="paraphrase",
        language="en",
        question=text,
        answerable=answerable,
        gold=(GoldRef(doc, anchor),) if answerable and anchor else (),
        reference_answer="x" if answerable else None,
        reference_facts=(),
        absence_terms=() if answerable else ("price",),
        provenance=Provenance("llm-assisted", "test", "2026-11-30"),
        review=Review("unreviewed", None, None, ""),
    )


def item(dataset: str, part: str, q: Question) -> Item:
    return Item(dataset, part, q)


def kinds(findings: list) -> list[tuple[str, str]]:  # type: ignore[type-arg]
    return [(f.kind, f.severity) for f in findings]


def test_the_same_question_in_a_split_that_was_read_is_a_problem() -> None:
    found = question_repeats(
        [
            item("a@v1", "dev", question("q1", "When does the cafeteria open and close?")),
            item("b@v1", "test", question("q2", "  when does the CAFETERIA open and close? ")),
        ]
    )
    assert kinds(found) == [("exact_repeat", "problem")]


def test_a_repeat_inside_one_split_is_only_noted() -> None:
    found = question_repeats(
        [
            item("a@v1", "dev", question("q1", "When does the cafeteria open and close?")),
            item("a@v1", "dev", question("q2", "When does the cafeteria open and close?")),
        ]
    )
    assert kinds(found) == [("exact_repeat", "note")]


def test_near_copies_with_opposite_labels_are_a_conflict() -> None:
    found = question_repeats(
        [
            item("a@v1", "dev", question("q1", "How much does a meal in the cafeteria cost?")),
            item(
                "a@v1",
                "dev",
                question("q2", "How much does the meal in the cafeteria cost?", answerable=False),
            ),
        ]
    )
    assert kinds(found) == [("conflicting_labels", "problem")]


def test_different_questions_are_left_alone() -> None:
    found = question_repeats(
        [
            item("a@v1", "dev", question("q1", "When does the cafeteria open and close?")),
            item("a@v1", "dev", question("q2", "Who approves a travel expense above the limit?")),
        ]
    )
    assert found == []


def test_a_short_question_is_not_a_near_copy_just_for_sharing_two_words() -> None:
    found = question_repeats(
        [
            item("a@v1", "dev", question("q1", "Backup time?")),
            item("a@v1", "dev", question("q2", "Backup window?")),
        ]
    )
    assert found == []


def test_the_same_evidence_in_two_splits_is_a_leak() -> None:
    found = anchor_leakage(
        [
            item("a@v1", "dev", question("q1", "When does it open?")),
            item("a@v1", "test", question("q2", "At what hour do the doors open?")),
            item("a@v1", "dev", question("q3", "Which hour?", anchor="closes at 15:30")),
        ]
    )
    assert kinds(found) == [("anchor_across_splits", "problem")]
    assert found[0].items == ("a@v1:q1", "a@v1:q2")


def test_the_same_evidence_in_two_datasets_is_a_leak() -> None:
    found = anchor_leakage(
        [
            item("a@v1", "dev", question("q1", "When does it open?")),
            item("b@v1", "dev", question("q2", "What time do the doors open?")),
        ]
    )
    assert kinds(found) == [("anchor_across_datasets", "problem")]


def test_evidence_used_twice_in_one_split_is_not_a_leak() -> None:
    found = anchor_leakage(
        [
            item("a@v1", "dev", question("q1", "When does it open?")),
            item("a@v1", "dev", question("q2", "What time do the doors open?")),
        ]
    )
    assert found == []


def test_a_document_copied_into_another_corpus_is_found_and_a_different_one_is_not() -> None:
    text = "The cafeteria opens at 08:00 and closes at 15:30. Vegetarian meals are marked green."
    found = corpus_overlap(
        {
            "corpus/one": {
                "a.md": text,
                "b.md": "Badges are printed on Wednesdays by the front desk.",
            },
            "corpus/two": {
                "c.md": text.upper(),
                "d.md": "Phones are replaced after three years of use.",
            },
        }
    )
    assert [(f.kind, f.items) for f in found] == [
        ("document_in_two_corpora", ("corpus/one/a.md", "corpus/two/c.md"))
    ]


def test_role_counts_separate_each_split_and_count_unanswerable_questions() -> None:
    counts = role_counts(
        [
            item("a@v1", "dev", question("q1", "One two three four five?")),
            item("a@v1", "dev", question("q2", "Six seven eight nine ten?", answerable=False)),
            item(
                "a@v1", "test", question("q3", "Eleven twelve thirteen fourteen?", answerable=False)
            ),
        ]
    )
    assert counts == {
        "a@v1/dev": {"questions": 2, "unanswerable": 1},
        "a@v1/test": {"questions": 1, "unanswerable": 1},
    }
