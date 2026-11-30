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

from rag_engine.evaluation.crosscheck import fold
from rag_engine.evaluation.review_kit import SourceDataset, load_source

ROOT = Path(__file__).resolve().parents[2]
DATASETS = ("retrieval_hard_v2", "retrieval_mini_v2", "gate_heldout_v2")
AUDITS = ("question_audit_v2_semantic.json", "question_audit_gate_v2_semantic.json")
NOTES = ("audit_notes_v2.json", "machine_notes_gate_v2.json")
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
        for block in (b.strip() for b in text.split("\n\n") if b.strip()):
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
    take(
        "also in another set (word for word)", [r for r in by_key if r["machine_cross_dataset"]], 8
    )
    take(
        "unanswerable, but the audit says an absent term is present",
        [r for r in by_key if r["machine_audit_verdict"] == "incorrect"],
        6,
    )
    take(
        "unanswerable, but a passage looks like an answer",
        [
            r
            for r in by_key
            if r["expected_answerable"] == "no" and "looks-answerable" in _flag_ids(r)
        ],
        4,
    )
    take(
        "answerable, but the audit doubts the evidence",
        [
            r
            for r in by_key
            if r["expected_answerable"] == "yes"
            and _flag_ids(r) & {"other-passage-fits-better", "dense-gold-not-first"}
        ],
        BATCH_SIZE,
    )
    return list(chosen.values())


def write_batch(rows: list[dict[str, str]], outdir: Path) -> None:
    picked = first_batch(rows)
    with (outdir / "review_batch_01.csv").open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=["why_here", *COLUMNS])
        writer.writeheader()
        writer.writerows({"why_here": why, **row} for why, row in picked)
    lines = [
        "# First review batch\n",
        f"{len(picked)} questions, chosen by a fixed rule (`first_batch` in `review_pack.py`). "
        "Everything under *machine* is a program's opinion and is **not** a review; nothing here "
        "is human-reviewed until you decide and `review_kit.py apply` records it under your "
        "name. Spent set = already read to make a decision; the questions stay in the record "
        "either way.\n",
        "Decide each with one of:\n",
        *[f"- {option}" for option in OPTIONS],
        "",
    ]
    for number, (why, row) in enumerate(picked, 1):
        lines += [
            f"## {number}. `{row['dataset']}` / `{row['id']}`  ({row['split']}, "
            f"{'spent' if row['spent_set'] == 'yes' else 'not spent'})",
            f"*Why here:* {why}\n",
            f"- **Question ({row['language']}):** {row['question']}",
            f"- **Should be answerable:** {row['expected_answerable']}",
            f"- **Expected answer:** {row['expected_answer'] or '(none)'}",
            f"- **Exact source fragment:** {row['exact_source_fragment']}",
        ]
        if row["nearest_passage"]:
            lines.append(f"- **Nearest passage in the corpus:** {row['nearest_passage']}")
        lines += [
            f"- *Machine, audit:* {row['machine_audit_verdict']}"
            + (f" - {row['machine_findings']}" if row["machine_findings"] else ""),
            *(
                [f"- *Machine, other sets:* {row['machine_cross_dataset']}"]
                if row["machine_cross_dataset"]
                else []
            ),
            f"- *Machine, note:* {row['machine_proposed_note']}",
            "- **Your decision:** accept / edit / reject  (reason or edit: ______)\n",
        ]
    (outdir / "review_batch_01.md").write_text("\n".join(lines), encoding="utf-8")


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
        writer = csv.DictWriter(handle, fieldnames=list(COLUMNS))
        writer.writeheader()
        writer.writerows(rows)
    if args.first_batch:
        write_batch(rows, args.outdir)
    counts: dict[str, int] = {}
    for row in rows:
        counts[row["machine_proposed_action"]] = counts.get(row["machine_proposed_action"], 0) + 1
    print(json.dumps({"rows": len(rows), "by_machine_proposed_action": counts}, indent=1))
    print(f"pack: {target}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
