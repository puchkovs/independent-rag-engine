"""Build one table for a person to review: every question with what a reviewer needs to decide.

One row per question of the datasets given. The reviewer's columns (``decision``,
``edited_question``, ``edited_reference_answer``, ``notes``) are empty, and the table is applied
with the existing ``review_kit.py apply`` (it needs the ``dataset`` and ``id`` columns, which are
here). Everything a program says is in ``machine_*`` columns and labelled as such: the audit's
verdict, the cross-dataset findings, and a ``machine_proposed_action``. None of it is a review, and
nothing here writes to a dataset.

    uv run python eval/scripts/review_pack.py
    uv run python eval/scripts/review_pack.py --first-batch    # the 25 questions to look at first
"""

from __future__ import annotations

import argparse
import csv
import json
import re
from pathlib import Path
from typing import Any

from rag_engine.domain import Language
from rag_engine.evaluation.crosscheck import fold
from rag_engine.evaluation.review_kit import SourceDataset, load_source
from rag_engine.lexical.analysis import analyze

ROOT = Path(__file__).resolve().parents[2]
DATASETS = ("retrieval_hard_v2", "retrieval_mini_v2", "gate_heldout_v2")
AUDITS = ("question_audit_v2_semantic.json", "question_audit_gate_v2_semantic.json")
NOTES = ("audit_notes_v2.json", "machine_notes_gate_v2.json")
PROPOSALS = "machine_proposals_batch_01.json"
SPENT = {"retrieval_hard_v2": {"test"}, "gate_heldout_v2": {"test"}}
"""Splits that were already read to make a decision (docs/GATE_PLAN.md): not for tuning again."""
_WORD = re.compile(r"[^\W_]{3,}", re.UNICODE)
COLUMNS = (
    "dataset", "id", "split", "spent_set", "language", "type", "question", "expected_answerable",
    "expected_answer", "source_document", "exact_source_fragment", "nearest_passage",
    "machine_audit_verdict", "machine_findings", "machine_cross_dataset", "machine_proposed_action",
    "machine_proposed_note", "decision", "edited_question", "edited_reference_answer", "notes",
)  # fmt: skip
_ORDER = {"drop-or-rewrite": 0, "check-labels": 1, "look-closely": 2, "none": 3}


def sentence_around(text: str, anchor: str) -> str:
    start = text.casefold().find(anchor.casefold())
    if start < 0:
        return ""
    left = max(text.rfind(". ", 0, start), text.rfind("\n", 0, start))
    right = min(
        (i for i in (text.find(". ", start), text.find("\n", start)) if i >= 0), default=len(text)
    )
    return " ".join(text[left + 1 : right + 1].split())


def nearest_passage(question: str, corpus: dict[str, str]) -> str:
    """The corpus paragraph sharing the most words with the question (for an unanswerable one)."""
    wanted = set(_WORD.findall(fold(question)))
    best, best_score = "", 0.0
    for doc, text in corpus.items():
        for block in (b.strip() for b in text.split("\n\n") if b.strip() and not b.startswith("#")):
            words = set(_WORD.findall(fold(block)))
            score = len(wanted & words) / max(1, len(wanted | words))
            if score > best_score:
                best, best_score = f"{doc}: {' '.join(block.split())}", score
    return best


def proposed(verdict: str, cross: list[str]) -> tuple[str, str]:
    if cross:
        return "drop-or-rewrite", "the same question or fact is in another set that must stay apart"
    if verdict == "incorrect":
        return (
            "check-labels",
            "the audit found a check that fails on its face; it may be a false alarm",
        )
    if verdict == "doubtful":
        return "look-closely", "the audit could not show the link, or another passage fits as well"
    return "none", "no automatic objection (this is not a review)"


BATCH_SIZE = 25
OPTIONS = (
    "accept: the question and its label are right as they stand",
    "edit: right after a change (fill edited_question and/or edited_reference_answer)",
    "reject: not usable (say why in notes)",
)

HOW_TO = (
    "**How to confirm that nothing answers a question.** The nearest passage is not enough: the "
    "answer could be in another document, or in the other language. For each *unanswerable* "
    "question the entry lists (1) the terms searched, (2) **every** document of the corpus that "
    "contains any of them, (3) the documents to read in full (the topic in both languages). The "
    "corpora are tiny (18, 24 and 26 documents, 385 to 777 words), so the appendix at the end "
    "prints each whole, and reading it end to end is the surest check. For an *answerable* "
    "question, check that the quote answers it and that no other document gives a different "
    "answer to the same words.\n"
)


def _flag_ids(row: dict[str, str]) -> set[str]:
    return {part.split(":", 1)[0] for part in row["machine_findings"].split(" | ") if part}


def first_batch(rows: list[dict[str, str]]) -> list[tuple[str, dict[str, str]]]:
    """The questions whose label matters most, in a fixed order, each with the reason it is here.

    1. a question word for word in another set (it decides whether that set may be used again);
    2. an unanswerable question the audit calls wrong on its face (it moves the refusal rate);
    3. an unanswerable question whose nearest passage looks like an answer;
    4. an answerable question whose evidence the audit doubts.
    """
    chosen: dict[tuple[str, str], tuple[str, dict[str, str]]] = {}

    def take(reason: str, picked: list[dict[str, str]], limit: int) -> None:
        for row in picked:
            key = (row["dataset"], row["id"])
            if key not in chosen and len(chosen) < BATCH_SIZE and limit > 0:
                chosen[key] = (reason, row)
                limit -= 1

    by_key = sorted(rows, key=lambda r: (r["dataset"], r["id"]))
    take("same text in another set", [r for r in by_key if r["machine_cross_dataset"]], 8)
    take(
        "selected by an automatic check",
        [r for r in by_key if r["machine_audit_verdict"] == "incorrect"],
        6,
    )
    take(
        "selected by an automatic check",
        [
            r
            for r in by_key
            if r["expected_answerable"] == "no" and "looks-answerable" in _flag_ids(r)
        ],
        4,
    )
    take(
        "selected by an automatic check",
        [
            r
            for r in by_key
            if r["expected_answerable"] == "yes"
            and _flag_ids(r) & {"other-passage-fits-better", "dense-gold-not-first"}
        ],
        BATCH_SIZE,
    )
    return list(chosen.values())


_FUNCTION_WORDS = (
    "the a an can could would should does did are was were has have had will shall may must "
    "not and "
    "or but for with from this that these those when where what who whom whose which how why much "
    "many long often one any each there their it its you your we our they after before about "
    "как что кто где когда какой какая какое какие сколько можно ли по при для или это на в с из "
    "за от до не и а но чем если"
)


def term_hits(question: str, absence: str, corpus: dict[str, str]) -> tuple[str, str]:
    """The stems looked for, and every document of the corpus that holds at least one of them.

    One nearest passage cannot show that nothing answers a question: the answer may sit in another
    document or in the other language. This lists *all* documents with any of the question's content
    stems or of the terms that must be absent, so that a reviewer reads each of them.
    """
    stems = {doc: set(analyze(text, Language.MIXED).split()) for doc, text in corpus.items()}
    common = {
        t
        for t in set().union(*stems.values())
        if sum(t in v for v in stems.values()) > 0.3 * len(stems)
    }
    plain = set(analyze(_FUNCTION_WORDS, Language.MIXED).split())
    wanted = {
        t
        for t in analyze(f"{question} {absence}", Language.MIXED).split()
        if len(t) >= 3 and t not in common and t not in plain
    }
    found: list[str] = []
    for doc in sorted(corpus):
        have = wanted & stems[doc]
        if have:
            found.append(f"{doc} [{', '.join(sorted(have))}]")
    return ", ".join(sorted(wanted)), "; ".join(found)


SOURCE_CHECKS = "source_checks_batch_01.json"
START = (
    ("gate_heldout_v2", "absent-5"),
    ("retrieval_hard_v2", "no-answer-10"),
    ("gate_heldout_v2", "near-miss-1"),
    ("gate_heldout_v2", "near-miss-13"),
    ("retrieval_mini_v2", "en-p7"),
)
"""The questions put first: a pair that is word for word in two sets, one question whose label an
automatic check disputed, one that depends on what a document leaves unsaid, and one answerable."""
_MARKERS = {
    "team / service / system": (
        r"\b(team|service|system|product|department)s?\b|команд|сервис|систем|продукт|отдел"
    ),
    "region / site": r"\b(region|site|location|country)\b|регион|площадк|стран",
    "version": r"\bversion\b|верси",
    "date / year / effective": r"\b(19|20)\d\d\b|\b(effective|valid|from)\b|действует|вступ|\bс \d",
    "transfer / exception": r"transfer|moved|observed|except|unless|перен|кроме|исключ",
    "completeness (only / all)": r"\b(only|all|no other)\b|только|единственн|\bвсе\b",
}


def marker_scan(corpus: dict[str, str], docs: list[str]) -> list[str]:
    """For each kind of scope marker, where it occurs in the given documents (a pattern search)."""
    lines = []
    for label, pattern in _MARKERS.items():
        found = []
        for doc in docs:
            hits = sorted({m.group(0) for m in re.finditer(pattern, corpus[doc], re.IGNORECASE)})
            if hits:
                found.append(f"{doc}: {', '.join(hits)}")
        lines.append(
            f"{label}: " + ("; ".join(found) if found else "not found in " + ", ".join(docs))
        )
    return lines


def _entry(
    number: int, why: str, row: dict[str, str], facts: dict[str, list[str]], corpus: dict[str, str]
) -> list[str]:
    key = f"{row['dataset']}:{row['id']}"
    lines = [
        f"## {number}. `{row['dataset']}` / `{row['id']}`  ({row['split']}, "
        f"{'spent' if row['spent_set'] == 'yes' else 'not spent'})",
        f"*Why here:* {why}\n",
        f"- **Question ({row['language']}):** {row['question']}",
        f"- **Should be answerable:** {row['expected_answerable']}",
        f"- **Expected answer:** {row['expected_answer'] or '(none)'}",
        f"- **Exact source fragment:** {row['exact_source_fragment']}",
    ]
    if row["expected_answerable"] == "no":
        lines += [
            f"- **Terms searched (stems):** {row['terms_looked_for']}",
            "- **Every document containing any of them:** "
            f"{row['documents_with_any_term'] or '(none)'}",
            f"- **Nearest passage:** {row['nearest_passage']}",
        ]
    if row["machine_cross_dataset"]:
        lines.append(f"- **Same text elsewhere:** {row['machine_cross_dataset']}")
    lines.append(f"- **Documents to read in full:** {row['documents_to_read']}")
    if key in facts:
        lines.append("- **Checked in the sources (facts, not opinions):**")
        lines += [f"  - {fact}" for fact in facts[key]]
        docs = [d.strip() for d in row["documents_to_read"].split(";") if d.strip().endswith(".md")]
        lines.append("  - Scope-marker search in those documents:")
        lines += [f"    - {line}" for line in marker_scan(corpus, docs)]
    lines.append("- **Your decision:** accept / edit / reject  (reason or edit: ______)\n")
    return lines


def _appendix(used: list[str], corpora: dict[str, dict[str, str]]) -> list[str]:
    lines = ["# Appendix: the whole corpora\n"]
    for name in used:
        corpus = corpora[name]
        lines.append(f"## Corpus of `{name}` ({len(corpus)} documents)\n")
        for doc in sorted(corpus):
            body = " ".join(corpus[doc].split("\n", 2)[-1].split()) if "\n" in corpus[doc] else ""
            lines.append(f"- `{doc}`: {body}")
        lines.append("")
    return lines


BLIND = [
    "why_here", "dataset", "id", "split", "spent_set", "language", "type", "question",
    "expected_answerable", "expected_answer", "source_document", "exact_source_fragment",
    "nearest_passage", "terms_looked_for", "documents_with_any_term", "documents_to_read",
    "decision", "edited_question", "edited_reference_answer", "notes",
]  # fmt: skip


def _write(
    outdir: Path,
    name: str,
    title: str,
    intro: list[str],
    entries: list[tuple[str, dict[str, str]]],
    corpora: dict[str, dict[str, str]],
    facts: dict[str, list[str]],
) -> list[str]:
    with (outdir / f"{name}.csv").open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=BLIND, extrasaction="ignore")
        writer.writeheader()
        writer.writerows({"why_here": why, **row} for why, row in entries)
    lines = [f"# {title}\n", *intro]
    used: list[str] = []
    for number, (why, row) in enumerate(entries, 1):
        if row["dataset"] not in used:
            used.append(row["dataset"])
        lines += _entry(number, why, row, facts, corpora[row["dataset"]])
    lines += _appendix(used, corpora)
    (outdir / f"{name}.md").write_text("\n".join(lines), encoding="utf-8")
    return used


def write_batch(
    rows: list[dict[str, str]],
    outdir: Path,
    corpora: dict[str, dict[str, str]],
    proposals: dict[str, dict[str, Any]],
    facts: dict[str, list[str]],
) -> None:
    enriched: list[tuple[str, dict[str, str]]] = []
    for why, row in first_batch(rows):
        proposal = proposals.get(f"{row['dataset']}:{row['id']}", {})
        stems, hits = term_hits(row["question"], row["absence_terms"], corpora[row["dataset"]])
        enriched.append(
            (
                why,
                {
                    **row,
                    "terms_looked_for": stems,
                    "documents_with_any_term": hits,
                    "documents_to_read": "; ".join(proposal.get("topic_docs", [])),
                    "machine_proposed_decision": proposal.get("decision", ""),
                    "machine_proposed_reason": proposal.get("reason", ""),
                    "machine_category": proposal.get("category", ""),
                },
            )
        )
    first = [e for k in START for e in enriched if (e[1]["dataset"], e[1]["id"]) == k]
    ordered = first + [e for e in enriched if e not in first]
    intro = [
        "This page holds the questions, their labels and their sources only: no recommendation and "
        "no verdict of the automatic audit. My proposed decisions are in "
        "`review_batch_01_machine.md`. **This is not a blind check**: you have already been shown "
        "my proposals for these questions in the conversation; the page only keeps them out of the "
        "way. Nothing here is human-reviewed until you decide and `review_kit.py apply` records "
        "it under your name. *Spent* = the set was already read to make a decision. The expected "
        "answers are the dataset's own labels, which are what you are checking.\n",
        "Decide each with one of:\n",
        *[f"- {option}" for option in OPTIONS],
        "",
        HOW_TO,
    ]
    _write(
        outdir, "review_batch_01", f"Review page: {len(ordered)} questions with sources",
        intro, ordered, corpora, facts,
    )  # fmt: skip
    machine = [
        "# Machine proposals for the review page (not decisions)\n",
        "Every decision here is **machine-proposed**: an opinion of the automatic audit and of my "
        "reading of the corpora, not a review, and none of it has been accepted. Selection rules: "
        "same text in another set; an unanswerable question the audit calls wrong on its face; an "
        "unanswerable question whose nearest passage looks like an answer; an answerable question "
        "whose evidence the audit doubts. "
        "Everything here is a program's opinion (the automatic audit and my reading of the "
        "corpora) and is **not** a review. The proposals were made from the whole corpus, not "
        "from the "
        "nearest passage alone; they may be wrong. Categories: *answer_absent* (the documents do "
        "not say), *sources_conflict* (documents contradict each other), *underspecified* (the "
        "question does not fix what it needs), *narrow_question* (the question asks for more than "
        "the quote supports).\n",
        "| # | Set / id | Why here | Audit | Category | Proposed | Reason |",
        "|---:|---|---|---|---|---|---|",
    ]
    for number, (why, row) in enumerate(ordered, 1):
        audit = row["machine_audit_verdict"] + (
            f": {row['machine_findings']}" if row["machine_findings"] else ""
        )
        machine.append(
            f"| {number} | `{row['dataset']}` / `{row['id']}` | {why} | {audit} | "
            f"{row['machine_category']} | **{row['machine_proposed_decision']}** | "
            f"{row['machine_proposed_reason']} |"
        )
    for key, proposal in proposals.items():
        if "proposed_question" in proposal:
            machine += [
                "",
                f"**Proposed edit of `{key}`** (history kept: the replaced wording is written "
                "into the review notes by `apply`, and the version-2 file stays on disk unchanged)",
                f"- was: {proposal['original_question']}  /  {proposal['original_answer']}",
                f"- proposed: {proposal['proposed_question']}  /  {proposal['proposed_answer']}",
            ]
        if proposal.get("affects"):
            machine += [
                "",
                f"**Also affected by the finding on `{key}`:** "
                + ", ".join(f"`{x}`" for x in proposal["affects"]),
            ]
    (outdir / "review_batch_01_machine.md").write_text("\n".join(machine) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", action="append", help="file stem under eval/datasets")
    parser.add_argument("--outdir", type=Path, default=ROOT / "eval_runs/review_pack")
    parser.add_argument(
        "--first-batch", action="store_true", help="also write the small first batch (CSV and page)"
    )
    args = parser.parse_args()
    sources: list[SourceDataset] = [
        load_source(ROOT / "eval/datasets" / f"{s}.json", ROOT) for s in (args.dataset or DATASETS)
    ]
    audits: dict[str, dict[str, object]] = {}
    for name in AUDITS:
        path = ROOT / "eval_runs" / name
        if path.exists():
            audits.update({a["key"]: a for a in json.loads(path.read_text("utf-8"))["audits"]})
    notes: dict[str, str] = {}
    for name in NOTES:
        path = ROOT / "eval/datasets" / name
        if path.exists():
            notes.update(json.loads(path.read_text("utf-8")))
    crosscheck = json.loads((ROOT / "eval_runs/dataset_crosscheck_v2.json").read_text("utf-8"))
    cross: dict[str, list[str]] = {}
    for finding in crosscheck["findings"]:
        if finding["severity"] != "problem":
            continue
        for item in finding["items"]:
            others = [o for o in finding["items"] if o != item]
            cross.setdefault(item, []).append(f"{finding['kind']} with {', '.join(others)}")
    rows: list[dict[str, str]] = []
    for source in sources:
        stem = source.name
        for q in source.dataset.questions:
            key = f"{stem}:{q.id}"
            audit = audits.get(key, {})
            flags = [f for f in audit.get("flags", []) if f["severity"] != "info"]  # type: ignore[attr-defined]
            verdict = str(audit.get("verdict", "not audited"))
            found = cross.get(f"{source.dataset.identifier}:{q.id}", [])
            action, why = proposed(verdict, found)
            note = notes.get(key, "")
            fragment = " || ".join(
                f"{ref.doc} :: {sentence_around(source.corpus[ref.doc], ref.anchor) or ref.anchor}"
                for ref in q.gold
            )
            rows.append(
                {
                    "dataset": stem,
                    "id": q.id,
                    "split": q.split,
                    "spent_set": "yes" if q.split in SPENT.get(stem, set()) else "no",
                    "language": q.language,
                    "type": q.type,
                    "question": q.question,
                    "expected_answerable": "yes" if q.answerable else "no",
                    "expected_answer": q.reference_answer or "",
                    "source_document": ", ".join(sorted({r.doc for r in q.gold})),
                    "absence_terms": ", ".join(q.absence_terms),
                    "exact_source_fragment": fragment
                    or f"(none; the terms below must not occur) {', '.join(q.absence_terms)}",
                    "nearest_passage": ""
                    if q.answerable
                    else nearest_passage(q.question, dict(source.corpus)),
                    "machine_audit_verdict": verdict,
                    "machine_findings": " | ".join(f"{f['id']}: {f['message']}" for f in flags),
                    "machine_cross_dataset": " | ".join(found),
                    "machine_proposed_action": action,
                    "machine_proposed_note": (why + (" - " + note if note else "")),
                    "decision": "", "edited_question": "", "edited_reference_answer": "",
                    "notes": "",
                }
            )  # fmt: skip
    rows.sort(key=lambda r: (_ORDER[r["machine_proposed_action"]], r["dataset"], r["id"]))
    args.outdir.mkdir(parents=True, exist_ok=True)
    target = args.outdir / "review_pack_v2.csv"
    with target.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(COLUMNS), extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
    if args.first_batch:
        proposals = json.loads((ROOT / "eval/datasets" / PROPOSALS).read_text("utf-8"))
        facts = json.loads((ROOT / "eval/datasets" / SOURCE_CHECKS).read_text("utf-8"))
        write_batch(
            rows, args.outdir, {src.name: dict(src.corpus) for src in sources}, proposals, facts
        )
    counts: dict[str, int] = {}
    for row in rows:
        counts[row["machine_proposed_action"]] = counts.get(row["machine_proposed_action"], 0) + 1
    print(json.dumps({"rows": len(rows), "by_machine_proposed_action": counts}, indent=1))
    print(f"pack: {target}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
