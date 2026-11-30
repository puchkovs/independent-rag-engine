"""Read-only cross-dataset check: repeats, conflicting labels, leakage between sets.

Loads every dataset given (version 2 of hard, mini and gate-heldout by default), validates each
against its corpus, and reports what ``question_audit`` cannot see because it looks at one dataset
at a time. Nothing in a dataset or a baseline is written or changed; the report goes to
``eval_runs/`` (not tracked).

    uv run python eval/scripts/dataset_crosscheck.py
"""

from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path

from rag_engine.evaluation.crosscheck import (
    anchor_leakage,
    corpus_overlap,
    items_of,
    question_repeats,
    role_counts,
)
from rag_engine.evaluation.review_kit import load_source

ROOT = Path(__file__).resolve().parents[2]
DEFAULT = ("retrieval_hard_v2", "retrieval_mini_v2", "gate_heldout_v2")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", action="append", help="file stem under eval/datasets")
    parser.add_argument(
        "--output", type=Path, default=ROOT / "eval_runs/dataset_crosscheck_v2.json"
    )
    args = parser.parse_args()
    stems = tuple(args.dataset or DEFAULT)
    sources = [load_source(ROOT / "eval/datasets" / f"{s}.json", ROOT) for s in stems]
    items = items_of([s.dataset for s in sources])
    corpora = {s.dataset.corpus: s.corpus for s in sources}
    findings = [
        *question_repeats(items),
        *anchor_leakage(items),
        *corpus_overlap(corpora),
    ]
    report = {
        "datasets": {s.dataset.identifier: s.dataset.manifest_hash for s in sources},
        "roles": role_counts(items),
        "counts": dict(Counter(f"{f.kind}/{f.severity}" for f in findings)),
        "findings": [f.as_dict() for f in findings],
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=1, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({k: report[k] for k in ("roles", "counts")}, indent=1, ensure_ascii=False))
    print(f"report: {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
