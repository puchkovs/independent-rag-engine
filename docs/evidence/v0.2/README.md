# Evidence for the v0.2.0 work (2026-11-30)

Selected results behind the statements in [../../V0_2_PLAN.md](../../V0_2_PLAN.md). The full runs live in
`eval_runs/` (outside Git); what is kept here is only what is needed to check a conclusion, with the
paths of the machine removed. Nothing here is a human review, and no file contains a key or a personal
document. Every figure is one run on one machine; none is a benchmark.

**Machine.** 4 vCPU, 7.9 GiB RAM shared with a desktop (1.3 to 2.5 GiB available during the runs), swap
full, Linux, Python 3.12. **Model.** `multilingual-e5-small` ONNX, the directory pinned by its digest
(`data/models/multilingual-e5-small/<revision>`; a snapshot of `intfloat/multilingual-e5-small`).
**Configuration.** The scripts write their own `rag.toml` in a temporary folder:
`[embedding] provider = "onnx", dimension = 384, max_input_tokens = 512, query_prefix = "query: ",
document_prefix = "passage: "`, `[retrieval] mode = "dense"`; queue defaults `queue_max_waiting = 8`,
`queue_max_wait_s = 30`.

| File | What | Command (from the repository root; `E5` is the model directory) |
|---|---|---|
| `queue_bursts.json` | 3 and 12 simultaneous query embeddings, bare adapter against the queue, 3 bursts each | `uv run python eval/scripts/queue_probe.py --embed-dir $E5 --output docs/evidence/v0.2/queue_bursts.json` |
| `queue_sustained_6_clients.json` | 180 s, 6 clients, every 5th call cancelled mid-flight; threads physically inside the model, RSS, threads, descriptors every 5 s | `uv run python eval/scripts/queue_probe.py --embed-dir $E5 --sustained-s 180 --clients 6 --cancel-every 5 --output ...` |
| `queue_sustained_14_clients_overload.json` | 90 s, 14 clients (more than the places), every 4th call cancelled, 10 ms back-off after a refusal | `... --sustained-s 90 --clients 14 --cancel-every 4 --output ...` |
| `baseline_repro_hard_v2_dev.json` | retrieval-hard@v2 dev, 53 answerable questions, three modes: means, latency and the number of per-question differences from the stored 2026-11-28 run (0) | `uv run python eval/scripts/retrieval_eval.py --model-dir $E5 --dataset eval/datasets/retrieval_hard_v2.json --split dev --include-unreviewed --output <run.json>`; the summary compares it with `eval_runs/baseline_v2/retrieval_hard_v2_dev.json` |
| `dataset_crosscheck_v2.json` | repeats, conflicting labels, shared evidence and copied documents across the three v2 datasets | `uv run python eval/scripts/dataset_crosscheck.py` |
| `review_start_5.md`, `.csv` | the first five questions to review, blind, with full evidence (a subset of the batch, in the batch's order) |
| `review_batch_01.md`, `.csv` | the 25 questions, **blind**: exact source fragments, for each unanswerable question the terms searched and every corpus document containing any of them, the documents to read in full, for the three disputed questions the checked facts and a scope-marker search (team, service, region, version, date, exceptions, completeness), the whole corpora as an appendix, and empty decision columns; no audit verdict and no proposed decision. Facts: `eval/datasets/source_checks_batch_01.json` |
| `review_batch_01_machine.md` | to open **after** deciding: the audit's findings and my proposed decision with its reason for each of the 25 (from `eval/datasets/machine_proposals_batch_01.json`); a program's opinion, not a review | Includes a proposed edit with the original wording, and the questions affected by the same finding. |

Apply decisions with `uv run python eval/scripts/review_kit.py apply --dataset eval/datasets/retrieval_hard_v2.json --dataset eval/datasets/retrieval_mini_v2.json --dataset eval/datasets/gate_heldout_v2.json --sheet <filled.csv> --reviewer "Your Name" --outdir eval/datasets`; it writes version 3 files and never overwrites.

What these do **not** show: the system soak (HTTP server, concurrent indexing, answers), the reranker,
Ollama or any hosted model, and the quality of the sufficiency gate. See the plan.
