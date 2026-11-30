# Plan for v0.2.0: measurable quality

Status: draft of 2026-11-30, written on `main` at `e4fc786` (v0.1.0 Alpha); the work it describes is on
the branch `v0.2/queue-and-dataset-checks` (draft pull request). Nothing here is released, and no v0.2.0 criterion is claimed as met. Every
number says where it came from; "not verified" means exactly that.

## 1. State found (audit of 2026-11-30)

Checked by running or reading the code and artefacts, not from the documents alone. Machine: 4 vCPU,
7.8 GiB RAM of which **2.2 GiB available**, swap full (4093 of 4095 MiB), disk 97 % full (5.3 GB free),
local models `multilingual-e5-small` (ONNX) and `bge-reranker-v2-m3` (int8), Ollama with
`qwen3.5:4b/9b` and two embedding models, **no provider API key in the environment**.

| Item | Status | Evidence |
|---|---|---|
| Tree, branch, CI | verified | clean tree, `main` = `e4fc786`, tag `v0.1.0` (pre-release), last CI run green (2026-11-29) |
| Quality gates | verified | ruff, format, mypy strict, import-linter (11 contracts), `uv lock --check`; **2252 passed, 11 skipped** (the skipped are `external`, needing model files) |
| Sufficiency gate code | implemented | `retrieval/sufficiency.py` (rule, thresholds, binding), `evaluation/gate_calibration.py`, `rag calibrate`; a calibration is bound to model, rule version and retrieval shape |
| Gate quality, headline figure | not reproduced today | 72.5 % correct refusals (29/40, Wilson 95 % [57.2, 83.9]) at 4.2 % false (4/96, [1.6, 10.2]) with the reranker. The reranker peaks at about 2.4 GiB; with 2.2 GiB available the project's own gate would refuse the run, so the figure is quoted from `eval_runs/gate_v2_final.json`. The interval lies wholly below 90 %: the target is unmet, not a matter of noise |
| **Held-out set is not independent** | **problem** | 3 of its 40 unanswerable questions are word for word in `retrieval-hard@v2` test (a split already read for gate research), and one hard-test question is in `retrieval-mini@v2` dev, which fed the calibration. The calibration set itself shares nothing with the held-out set. Per-question results were not stored, so the effect on 72.5 % cannot be computed: the bounds for the 37 remaining are 70.3 % (all three were refusals) to 78.4 % (none were) |
| Evaluation labels | verified, problem | all 185 questions of version 2 and all 136 of `gate-heldout@v2` are `unreviewed` (read from the files); the "100 reviewed questions" criterion is unmet |
| Automatic audit | verified | hard + mini: 170 correct, 15 doubtful, 0 incorrect. `gate-heldout@v2` (never audited before): **94 / 36 / 6**. The 6 "incorrect" are all "absent term occurs in the corpus" on unanswerable questions; reading the passages of 4 of them, the term check fired on scattered word stems and the labels look right (a machine reading, not a review) |
| Unanswerable counts | problem | hard 30 (15 dev, 15 test), mini 8, gate set 40: far below the 100 / 100 / 200 that `GATE_PLAN.md` needs for a result that can demonstrate 90 % |
| Retrieval baseline | **reproduced** | hard v2 dev, 53 answerable, dense / hybrid / lexical: **0 per-question differences** from the stored run (`eval_runs/baseline_repro_2026-11-30/`, 30 s, peak RSS 1334 MiB, dense p50 15.4 ms against 15.1) |
| Embedding concurrency | defect reproduced, then fixed | bare adapter, real E5: 3 simultaneous queries gave 1 served and 2 `E_RESOURCE_GATE`; 12 gave 1 and 11. Those refusals were `retryable: false` with no `Retry-After`, although `API.md` said otherwise |
| Local Ollama end to end | **not verified** | `llm_smoke.py` refuses: needs 4.1 GiB, 2.17 available, swap free 0. Not worked around |
| Hosted LLM | not re-run | no credential in the environment; the 2026-11-29 result (14 questions, one model) stands as it was |
| Reranker under concurrency | not verified | not measured; the model does not fit with the rest on this machine at the moment |
| Docs against code | small mismatch | `review_kit.py` docstring says version 1 is the default; the code uses version 2 |

## 2. Scope of v0.2.0

Only the three directions below. "Required" blocks the tag; "later" does not and is not started.

### A. Reviewed data and a measurable sufficiency gate

*Problem.* No label has been reviewed by a person, the unanswerable sets are too small to show 90 %,
every existing question has been seen (section 3), and the "independent" held-out set overlaps a spent
one. **No independent final test exists today.**

*Change.*
1. **Required.** A person reviews the existing 321 questions through the review pack (first the 25 of
   `docs/evidence/v0.2/review_batch_01.md`). Reviewed, they become *development material and regression
   data*, and `dataset_crosscheck.py` must be clean on them. They are **not** a final test and are not
   re-declared independent: a repeated question is decided by the reviewer (reject the copy, or keep
   both and say so), and the set stays marked as spent.
2. **Required.** New questions (section 4 gives the sizes) for calibration and for the sealed final
   set, written after the method is frozen, from material not used in development, drafted by a source
   other than any judge, **every one reviewed by a person**, the final set sealed by digest.
3. **Required.** WP1 to WP4 of [GATE_PLAN.md](GATE_PLAN.md): diagnosis on development only, candidates
   chosen by the rule fixed in advance, thresholds on calibration only, the final set read once.

*Acceptance (the gate targets do not move: correct refusals >= 90 %, false refusals <= 10 %).*
- **met** = the point estimates on the sealed final set reach both targets, with the sample sizes and
  Wilson 95 % intervals printed next to them;
- **demonstrated** = the interval is on the right side of the target too (lower bound >= 90 % for correct
  refusals, upper bound <= 10 % for false ones);
- the quality of the gate is **accepted** only when it is *met* on a sealed, reviewed final set of at
  least the size chosen in section 4, read once; a single measurement that misses is **not accepted**, and
  a single measurement that hits is a point estimate with an interval, not a proof;
- if the targets are not met the gate stays "not accepted", 0.2.0 stays an Alpha / pre-release, the
  release notes say so, and what is still needed is listed (a new final set is required for the next try).

*Verification.* `dataset_crosscheck.py`, `audit_questions.py`, `rag eval validate`, `rag calibrate run
--holdout`, and the frozen record in an ADR before the final set is opened.

*Dependencies and limits.* The owner's review time. Reranker runs need at least 3.5 GiB available (2.4 GiB
peak plus 1 GiB headroom). Nothing here may be tuned on a spent or exposed set.


### B. A bounded queue in front of the embedder

*Problem.* One inference at a time: of simultaneous searches one was served and the rest refused at
once (240 of 360 requests in the hard soak).

*Change (done in code, uncommitted).* `embedding/bounded.py`, used for the in-process ONNX embedder only
(Ollama serves concurrent requests and is left as it is): calls are served one at a time in arrival
order; at most `queue_max_waiting` (default 8) wait, for at most `queue_max_wait_s` (default 30);
both refusals are the retryable `503 E_RESOURCE_GATE` with `Retry-After: 1` and
`context.reason` = `queue_full` or `queue_timeout`. A waiting caller that is cancelled leaves the
queue; a caller cancelled while its own inference runs stops waiting, and the next call starts only when
that inference has really ended. No event-loop primitive is shared, so the command line's short loops
and the service's loop can use one queue; a closed loop's waiter is skipped. No new dependency, no new
error code.

*Acceptance.* (1) no overlap of two calls ever reaches the provider; (2) the queue size and the wait are
bounded and configurable; (3) cancellation leaves no stuck turn; (4) overload is a documented, retryable
503; (5) the hard soak (10 min, 3 clients, concurrent indexing) still passes its eight criteria, with
refusals falling from 240 of 360 to those the bounds allow.

*Verification (review of 2026-11-30).*
- Order and bound: FIFO with a cancelled waiter in the line, the size limit, the wait limit, zero waiting
  room (`tests/unit/test_bounded_embedder.py`, 15 tests, including exceptions, mixed documents and
  queries, two event loops, a dead loop, a provider that fails before it starts, container wiring).
- **Cancellation against the real adapter, measured at the model** (`tests/contract/test_onnx_release.py`,
  a backend that counts the threads physically inside it): cancelling a running call, then three more,
  never has two threads in the model; and when the caller's event loop *ends* mid-inference (what the
  command line does) the next call used to get a non-retryable `E_RESOURCE_GATE` from the adapter. The
  adapter now has `wait_idle()`, the queue awaits it before the next inference, and the test fails
  without it.
- HTTP: a refusal is `503`, `retryable: true`, `Retry-After: 1`, `context.reason`
  (`tests/api/test_overload_problem.py`). The review found that the answer path (`/v1/answers`) returned the
  same 503 *without* `Retry-After`; fixed with one shared helper and a test for both routes.
- **Bounded stress of the queue alone on the real E5 model** (`eval/scripts/queue_probe.py --sustained-s`;
  results in `docs/evidence/v0.2/`; 4 vCPU, 1.3 to 2.4 GiB available while it ran): 180 s with 6 clients and a
  fifth of the calls cancelled in the middle: 14 591 served, 3 564 cancelled by the caller, 0 refused,
  p50 66 ms, p95 82 ms; 90 s with 14 clients (more than the 9 places) and cancellations: 7 366 served,
  40 963 `queue_full`, 2 524 cancelled, p50 98 ms, p95 125 ms. In both: at most **1 thread inside the model
  at any time**, none left inside at the end, queue empty and idle at the end, RSS 1.1 GiB flat (peak
  1141 and 1136 MiB; start to end -27 and -11 MiB), 11 threads and 10 descriptors at the start, the
  maximum and the end; the queue held at most 5 and 8 waiting.
- **This does not replace the system soak** (HTTP server, concurrent indexing, 10 minutes, eight
  criteria). A shortened soak was attempted and refused by the project's own memory gate (2.37 GiB
  available, 2.5 needed); it was not loosened. Acceptance criterion 5 stays **not verified**.

*Risks that remain.* (1) A caller's cancellation never interrupts the model: a cancelled call still costs
its inference time, and a client that cancels in a loop wastes capacity (bounded by the queue). (2) The
turn is released when the Python task ends; if the process is killed, nothing matters. (3) `wait_idle` has
no timeout of its own: it waits as long as an inference runs (milliseconds to a few seconds on this
model). (4) The queue is per embedder instance: a server that also indexes holds two (see below). (5)
Ollama is deliberately not queued. (6) The reranker is untouched and its behaviour under concurrency is
unmeasured.

*Dependencies and limits.* Searches share one embedder; the indexing worker of a server loads a second
instance with its own queue (a memory cost already documented), so indexing and search do not wait for
each other. Making them share one instance would save about 1.2 GiB but is a separate change and is
**later**. Whether the reranker needs the same treatment is **later**, on a measurement.

### C. Wider end-to-end check with a real model

*Problem.* One hosted model, 14 questions, lexical judge, uncalibrated gate; the local Ollama path has
never run.

*Change.* **Required:** one end-to-end run of `generation_eval.py` through local Ollama (`qwen3.5:4b`) over
the reviewed questions, reported as a separate result from the hosted one. **Later:** more models and
providers, and a semantic or human judge (a judge counts only after `calibrate_judge`: agreement ≥ 90 %,
kappa ≥ 0.8, on a human-labelled sample that does not exist yet).

*Acceptance.* The run completes through the memory gate without loosening it, writes its report, and the
report states the model, memory, questions, latency and the judge's limits. The answer prompt, the
20-character floor and the strict citation check stay as they are (TD-1 to TD-4 are **later**).

*Verification.* `llm_smoke.py` (gate), then `generation_eval.py --llm ollama --model qwen3.5:4b`,
following [LLM_VERIFICATION.md](LLM_VERIFICATION.md).

*Dependencies and limits.* Needs 4.1 GiB available and 0.5 GiB free swap; today 2.17 GiB and none. The
owner must free the machine (or use another one). A hosted re-run needs the owner to provide a key in
the environment; no key is read from, or written to, the repository.

### Later (not in v0.2.0)

Slimmer storage ([ADR 0022](adr/0022-slimmer-storage.md)), a lighter reranker, a second prompt version
(TD-1 to TD-4), macOS in CI, chunking and retrieval experiments (only on reviewed labels), a shared
embedder for indexing and search, a queue for the reranker.

## 3. Data: what was found, what was exposed, what can still be independent

**Three different categories, not to be mixed** (`eval/scripts/dataset_crosscheck.py`,
`eval/scripts/audit_questions.py`; 321 questions):

| Category | What | Items |
|---|---|---|
| **Exact duplicates across sets** (a fact, not an opinion) | the same question text in two sets, over different corpora (no document is shared between the corpora) | `retrieval-hard@v2/no-answer-6` = `gate-heldout@v2/absent-6` ("Who is the data protection officer?"); `no-answer-10` = `absent-5` (bicycle storage); `no-answer-22` = `near-miss-15` (price of a cafeteria lunch, Russian); `no-answer-18` (hard test) = `retrieval-mini@v2/ru-n1` (mini dev; year-end bonus, Russian). All four are unanswerable in both sets |
| **Exact repeats inside one set** (noted, not leaks) | in `gate-heldout@v2`, the Russian question of an English-document twin equals the Russian question of the Russian-document twin, so one text counts twice with different gold documents | `en_library-2-cross`/`ru_library-2-same`, `en_phones-1-cross`/`ru_phone-1-same`, `en_audit-1-cross`/`ru_audit-1-same`, `en_mentoring-2-cross`/`ru_mentor-2-same`; they make the effective sample smaller than its count |
| **Conflicting labels** (the same or a near-identical question labelled differently) | none found | 0 |
| **Near repeats** (similar wording) | 7, all inside one set: hard negatives that differ by design (database against laptop backups, vacation policy versions, remote-work years) and English and Russian twins | noted |
| **Machine suspicions** (an opinion of a program; not a finding of error) | `hard` + `mini`: 15 doubtful (6 dense close call, 4 another passage fits better, 3 gold not ranked first, 2 near duplicate), 0 incorrect. `gate-heldout`: 36 doubtful (31 unanswerable questions whose nearest passage scores high, 10 answerable near duplicates) and 6 "incorrect", all the check "an absent term occurs" on unanswerable questions | to be decided by the reviewer; of 4 of the 6 I read the passages and the labels look right, which is a reading and not a review |

**What each set was used for, and what that leaves** (counters from `eval_runs/test_access.json`):

| Set | Questions (unanswerable) | What was done with it | Role now |
|---|---|---|---|
| `retrieval-hard@v2` dev | 68 (15) | development: retrieval decisions (ADR 0013, 0014, 0018), gate rules fitted, reranker bake-off, 21-question calibration with mini dev | development / regression material |
| `retrieval-mini@v2` dev | 28 (6) | the same | development / regression material |
| `retrieval-hard@v2` test | 73 (15) | read for the v2 baseline (counter 1); the v1 split of the same questions was read twice for gate research | **spent**: a historical number, not a final |
| `retrieval-mini@v2` test | 16 (2) | read once for the v2 baseline | **spent** |
| `gate-heldout@v2` | 136 (40) | read once for the 72.5 % / 4.2 % result; overlaps hard test (3) | **spent** and not independent |
| all 321 | | the automatic audit, its notes, the review pack, and in this session a reading of four passages | **exposed**: every one has been seen by the people and tools that design the method |

**Conclusion.** None of the existing questions can be a sealed final test, and the spent sets stay spent
([GATE_PLAN.md](GATE_PLAN.md) rule 2). Once reviewed, the two *dev* splits are legitimate development
material (21 unanswerable, 75 answerable). The final set must be new questions written after the method
and its thresholds are frozen, kept outside the development environment, identified by a digest in the
repository and opened once. The four duplicated questions are **not** replaced automatically: the
reviewer decides, and whatever is decided, the sets stay labelled spent. Replacing a question in a read
set and calling the set independent again would be a new final set in disguise.

## 4. How much new data: precision, budget and acceptance

The number follows from what the measurement must be able to say. For a target of 90 % correct refusals,
`P(met)` is the chance that the point estimate reaches 90 % and `P(demonstrated)` the chance that the
Wilson lower bound does too, for a gate whose true rate is given (exact binomial; false refusals are the
mirror image with a 10 % target and an upper bound):

| unanswerable in the final set | smallest count that is *met* | smallest count that is *demonstrated* | true rate 88 % | 90 % | 92 % | 94 % | 96 % |
|---:|---:|---:|---|---|---|---|---|
| 60 | 54 (90.0 %) | 59 (98.3 %) | 0.41 / 0.00 | 0.61 / 0.01 | 0.80 / 0.04 | 0.93 / 0.12 | 0.99 / 0.30 |
| 100 | 90 (90.0 %) | 96 (96.0 %) | 0.33 / 0.01 | 0.58 / 0.02 | 0.82 / 0.09 | 0.96 / 0.28 | 1.00 / 0.63 |
| 150 | 135 (90.0 %) | 143 (95.3 %) | 0.27 / 0.00 | 0.57 / 0.01 | 0.85 / 0.08 | 0.98 / 0.32 | 1.00 / 0.75 |
| 200 | 180 (90.0 %) | 189 (94.5 %) | 0.23 / 0.00 | 0.56 / 0.02 | 0.88 / 0.12 | 0.99 / 0.46 | 1.00 / 0.89 |

(each cell: P(met) / P(demonstrated).) Half-width of the 95 % interval at an observed 90 %: 8.5 points at
50, 6.0 at 100, 4.8 at 150, 4.2 at 200. For answerable questions (false refusals), 100 questions can
demonstrate at most 4 refusals, 150 at most 7, 200 at most 11, 300 at most 19.

What this says: (1) with 100 unanswerable questions a gate whose true rate is only 88 % still *meets*
the target a third of the time, so a point estimate on 100 is weak evidence of acceptance, while a gate at
96 % *demonstrates* it only 63 % of the time; (2) 200 raises that to 89 % and shrinks the interval to
about 4 points; (3) below 60 nothing useful can be said. The 700 of the earlier draft is not a
requirement; it was a budget guess. Three options, to be chosen against the owner's time:

| Option | Dev (new, beside the 96 reviewed dev questions) | Calibration (new) | Final (new, sealed) | New questions | What it can claim |
|---|---|---|---|---:|---|
| **Minimum** | 40 unanswerable | 60 unanswerable + 90 answerable | 100 unanswerable + 150 answerable | 440 | *met* with a wide interval; *demonstrated* only if the gate is at about 96 % or better; false refusals demonstrated at 4 % or better |
| **Recommended** | 60 unanswerable | 80 unanswerable + 120 answerable | 150 unanswerable + 200 answerable | 610 | *demonstrated* at 96 % with 75 % probability, interval about 5 points |
| **Plan** (`GATE_PLAN.md`) | 100 + 150 | 100 + 150 | 200 + 300 | about 900 | *demonstrated* at 94 % with 46 %, at 96 % with 89 % |

Why these numbers: the final set sets the claim (table above); the calibration set must place one threshold
at the 10 % false-refusal quantile of the answerable scores, whose standard error is 3 points at 100
answerable and 2.4 at 150, with enough unanswerable questions (60 to 80) that the chosen threshold is not
decided by one question; development needs at least 20 questions of each kind of unanswerable (near miss,
out of scope, partially answerable) for WP1 to say which kind slips through. The review time is an
assumption: at 60 questions an hour the options are about 7, 10 and 15 hours of reading; the 25-question
batch will give the real speed, and the choice should be revisited with it. A cheaper way to the same
precision does not exist: fewer questions only widen the interval.

## 5. Resources and how to run what is blocked

Measured on 2026-11-30 (read-only): 7.9 GiB RAM; anonymous memory 4.3 GiB, page cache 2.4 GiB,
`MemAvailable` 2.4 to 2.6 GiB; swap 4.0 of 4.0 GiB used by cold pages of the desktop (Chrome,
claude-desktop, gnome-shell); disk 5.3 GB free. The project's gates decide on available RAM and, for a
language model, on free swap; they were not loosened and no process was stopped. Swap does not need to be
emptied; what matters is how much RAM is available *without* swapping the working set of a model.

| Job | Needs (project gate) | Today | Suggested mode |
|---|---|---|---|
| E5 retrieval, queue tests, audits, calibration on dense | about 1.2 GiB + 1 GiB | runs | as done |
| System soak with the queue | 2.5 GiB (3.7 with indexing) | refused at 2.37 | run it unattended when the desktop is idle (Chrome and claude-desktop hold about 1.6 GiB resident between them), `--workers 3` without churn first, then with it |
| Reranker bake-off, reranked gate | 3.5 GiB | refused | the same window; one heavy model at a time |
| Local Ollama `qwen3.5:4b` | 4.1 GiB and 0.5 GiB free swap | 2.2 and 0 | **point `[llm].base_url` at another machine** that has the memory (nothing in the engine changes), or pull a smaller chat model (a download: needs the owner's yes); neither is done here |
| Hosted run (Groq or other) | a key in the environment | no key | the owner exports the key for one session; it is read from the environment only |

To keep the OOM killer from choosing the desktop, a heavy run can be started inside a memory-capped
scope (`systemd-run --user --scope -p MemoryMax=3G ...`, not tried here); the project's watchdog already stops a run
below 0.45 GiB available.

## 6. Done and measured (details in `docs/evidence/v0.2/`)

- Queue, its review and the bounded stress test: section 2 B.
- Cross-dataset check: section 3. Review: the first batch of 25 questions is in
  `docs/evidence/v0.2/review_batch_01.md` and `.csv` (accept, edit or reject each; the table is applied
  with `review_kit.py apply`); all rows are unreviewed until a person decides.
- Baseline retrieval reproduced exactly (hard v2 dev, 53 questions, 0 differences in three modes).
- The unstable test (`test_the_latency_of_a_question_does_not_include_the_pacing_wait`) failed once under
  load with a total wait of 2.97 s against a threshold of 3.0 s. Cause: the pacer waits for the interval
  minus the time the previous request took, so on a slower or busier machine the total wait shrinks; the
  test read the real clock. It now runs the pacer and the question stopwatch on one virtual clock, asserts
  the exact total wait (0.3 s for every request after the first) and a latency of zero; moving the pacing
  inside a question's clock makes it fail.

## 7. What needs the owner

1. Decide the 25 questions of `review_batch_01.md` and tell me how long it took (it sets the data plan).
2. Choose the data option of section 4 (or give a review budget) and the release rule of section 2 A.
3. Provide memory for the blocked jobs (section 5), another machine for Ollama, or a hosted key.
4. Review time for the new calibration and final sets.
5. Disk is 97 % full (5.3 GB free).

## 8. Remaining work to v0.2.0

Review of the queue pull request, then, independent of the owner: nothing else is open that fits this
machine. Waiting for the owner or for memory: soak with the queue; reviewed dataset version 3; WP0 data
of the chosen option; WP1 to WP4 of the gate plan; the Ollama run; release notes that say what was met,
what was demonstrated and what was not. Quality is **not accepted** until the final set says otherwise.
