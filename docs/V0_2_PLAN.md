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
| **Held-out set: spent, only partly independent** | **problem** | 3 of its 40 unanswerable questions are word for word in `retrieval-hard@v2` test (a split already read for gate research), over a different corpus; none of its questions is in the calibration data (hard dev and mini dev). Its adoption into the gate's code and ADR 0020 followed its read (section 3). Per-question results were not stored, so the effect of the 3 on 72.5 % cannot be computed: the bounds for the 37 remaining are 70.3 % (all three were refusals) to 78.4 % (none were) |
| Evaluation labels | verified, problem | all 185 questions of version 2 and all 136 of `gate-heldout@v2` are `unreviewed` (read from the files); the "100 reviewed questions" criterion is unmet |
| Automatic audit | verified | hard + mini: 170 correct, 15 doubtful, 0 incorrect. `gate-heldout@v2` (never audited before): **94 / 36 / 6**. The 6 "incorrect" are all "absent term occurs in the corpus" on unanswerable questions; reading the passages of 4 of them, the term check fired on scattered word stems and the labels look right (a machine reading, not a review) |
| Unanswerable counts | problem | hard 30 (15 dev, 15 test), mini 8, gate set 40: far below the 100 / 100 / 200 that `GATE_PLAN.md` needs for an interval that can clear 90 % |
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

*Acceptance (the gate targets do not move: correct refusals >= 90 %, false refusals <= 10 %; both must hold).*
- **Target reached (point estimate):** on the sealed final set the point estimates reach both targets.
- **Interval clears the target:** the lower bound of the 95 % two-sided Wilson interval of the correct
  refusal rate is >= 90 % *and* the upper bound of the false refusal rate is <= 10 %. This describes the
  sample under the assumptions of section 4; it is not a proof of the true rate and the plan does not
  call it one.
- Sample sizes and both intervals are printed next to every figure; clusters (the same fact asked in two
  languages) are counted and a cluster-aware interval is given beside the plain one.
- The quality of the gate is **accepted** only if the target is reached on a sealed, reviewed final set of
  at least the size chosen in section 4, read once, with the method and thresholds frozen in an ADR
  before it was opened. Reaching the target on one measurement is a point estimate with an interval, not
  a reason to stop checking; missing it is **not accepted** and the sample is not enlarged afterwards
  (section 4).
- If the targets are not reached the gate stays "not accepted", 0.2.0 stays an Alpha / pre-release, the
  release notes say so, and what is still needed is listed (a new final set is needed for the next try).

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
turn is released when the Python task ends; if the process is killed, nothing matters. (3) A *hung* inference cannot be killed: its worker thread stays inside the model, so capacity is
lost until it returns. It cannot hold callers indefinitely, though: waiting calls are refused after
`queue_max_wait_s` (`queue_timeout`), callers beyond the places at once (`queue_full`), and a turn that
finds the model still busy with an abandoned call waits `queue_idle_wait_s` (30 s, `wait_idle` with a
timeout) and is refused with `model_busy`; **no refusal ever starts a second inference** (tested with a
backend that hangs and counts the threads inside the model). What remains is that a model that never
returns needs a restart; the refusals say which reason applies. (4) The queue is per embedder instance: a server that also indexes holds two (see below). (5)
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

## 3. Data: what was found, what each set was used for

**Reading a question, or running an automatic audit over it, is not tuning.** What counts against a
set's independence is a *decision* taken from its *results* (a rule, a model, a default, a threshold, a
prompt, an algorithm). The table lists, per set, what was viewed, what was decided from it, and whether
any threshold, prompt or algorithm changed. Where the history cannot be established the conservative
reading is kept and said.

| Set (questions; unanswerable) | Results viewed | Decisions taken from them | Thresholds / prompts / algorithms changed | What cannot be established, and the role kept |
|---|---|---|---|---|
| `retrieval-hard@v2` dev (68; 15) | per-question retrieval metrics for three modes; six gate rules fitted on it; reranker bake-off; the five-fold cross-validation of ADR 0020 (with mini dev, 21 unanswerable); the label audit | ADR 0018: dense default kept, reranker off, gate criterion left open, the "dense OR coverage" policy rejected; ADR 0020: reranker logit chosen over dense and combined rules | the gate rule changed from version 1 to 2 (signal precedence; commit `2ff2ec2`). **No threshold is shipped** (the gate is open until `rag calibrate` runs on a user's index); no prompt; retrieval defaults untouched ("nothing tuned", `BASELINE_V2.md`). Labels changed v1 to v2 after the audit | nothing to hide: this is the development set. Role: development and regression |
| `retrieval-mini@v2` dev (28; 6) | the same kinds of results; ADR 0013/0014 saturation | ADR 0013 (dense default), ADR 0014 (reranker off) | none beyond the above | its 14 live-run questions (first 8 answerable and 6 unanswerable in file order, both splits) were read in every hosted round; those rounds changed provider handling (retries, rate limits, token allowance on retry), **not** `answer.v1`, the 20-character floor or the citation check (`RELEASE.md`, TD-1 to TD-4 recorded instead). Role: development; the live-run questions are exposed |
| `retrieval-hard@v2` test (73; 15) | the v1 split of the same questions read twice (gate research on 2026-11-28; baseline), the v2 split once (baseline): aggregate retrieval metrics, and for the gate the rates of each fitted rule | ADR 0018 policy statements (a fitted combination "overfit", "dense OR coverage" refused almost nothing) and the confirmation of the dense default | none made *from* it that the documents record: rules were fitted on dev and applied to test without refitting | whether the aggregate rates shaped which policies were rejected: ADR 0018 says they did. **Spent** (a second read ends its held-out status) |
| `retrieval-mini@v2` test (16; 2) | read once for the baseline; part of the live-run questions | confirmation only | none | **Spent** |
| `gate-heldout@v2` (136; 40) | read once, aggregate rates only (per-question results were not stored): 72.5 % / 4.2 % with the reranker logit, 32.5 % / 6.3 % with dense | ADR 0020 was accepted after the read; the docstring of `sufficiency.py` cites the held-out numbers as the reason for the precedence | rule version 1 to 2 committed at 08:47 (+03) on 2026-11-28; the read file is stamped 06:16 (local, +03), about two and a half hours earlier. No threshold, prompt or other algorithm | the run file states `chosen_before_held_out: ["rerank_top"]`, but the same script wrote it after the read and there is no independent timestamp of the decision. **Conservative reading: the read informed the algorithm and the ADR.** It was built from fact tables by the same generator family as the hard set, so it is also close to it in style. **Spent** and not an independent final |
| all 321 | the automatic audit, the audit notes, the review pack, and in this work a reading of the passages behind 25 questions | none about the gate or the retrieval | none | exposure of this kind (reading, auditing) does not by itself change independence; it does mean no existing question can be *sealed*, because the people designing the method have seen them |

**Categories of finding, kept apart** (`dataset_crosscheck.py`, `audit_questions.py`):

| Category | What | Items |
|---|---|---|
| **Exact duplicates across sets** (fact) | the same question text in two sets over **different corpora**; no document is shared by the corpora (`hard_v1` 26 documents, `gate_v2` 24, `mini_v1` 18; no pair of documents with 90 % shared five-word shingles) | `hard/no-answer-6` = `gate/absent-6` (data protection officer); `no-answer-10` = `absent-5` (bicycle); `no-answer-22` = `near-miss-15` (price of a cafeteria lunch, Russian); `hard/no-answer-18` = `mini/ru-n1` (year-end bonus, Russian). Reading the whole corpora for the pilot, all four are unanswerable in **each** corpus |
| **Exact repeats inside one set** (fact, noted) | in `gate-heldout@v2` the Russian question of an English-document twin equals the Russian question of the Russian-document twin | `en_library-2-cross`/`ru_library-2-same`, `en_phones-1-cross`/`ru_phone-1-same`, `en_audit-1-cross`/`ru_audit-1-same`, `en_mentoring-2-cross`/`ru_mentor-2-same`; they make the effective sample smaller than its count |
| **Conflicting labels** (fact) | same or near-identical text labelled differently | none |
| **Near repeats** (fact, noted) | 7, all inside one set: hard negatives that differ by design, and English and Russian twins | noted |
| **Machine suspicions** (an opinion, not a finding) | `hard` + `mini`: 15 doubtful, 0 incorrect; `gate-heldout`: 36 doubtful and 6 "incorrect" (all "an absent term occurs") | to be decided by the reviewer; in the pilot all 6 flagged unanswerable questions look right to me after reading the whole corpus; I changed no label |
| **A defect found by reading** (fact) | `en_holidays.md` and `ru_holidays.md`, twins, give different closed days (25 December and 1 January against 31 December and 8 March); and `en_release.md` (Tuesday 14:00 UTC) against `ru_release.md` (Thursday 16:00 Moscow time) | these make two questions ambiguous (pilot items 15 and 19) |

**What the repeats mean with different corpora.** Because the answerability of a question depends on the
corpus, the same text over another corpus is a different test item: the retrieval, the scores and the
nearest passages differ. What is shared is the *wording and the design of the near miss*. For the fitting
of the gate the effect is nil as far as the record shows: thresholds and rules were fitted on hard dev and
mini dev, and no repeated text of `gate-heldout@v2` is in them; the one repeat that touches calibration
data (`mini/ru-n1`) is in hard test, not in the held-out set. For independence the effect is that three
of the held-out set's 40 unanswerable questions were also read in a spent split. The four duplicated
questions are **not** replaced: the reviewer decides, and the sets stay spent. Replacing a question in a
read set and calling the set independent again would be a new final set in disguise.

**Conclusion.** No existing question can be a sealed final test. Once reviewed, the two *dev* splits are
legitimate development material (21 unanswerable, 75 answerable). The final set must be new questions
written after the method and its thresholds are frozen, kept outside the development environment,
identified by a digest in the repository and opened once.

## 4. How much new data: precision, budget and acceptance

**Fixed before any final result is seen.** Two metrics on two different groups of questions: the *correct
refusal rate* on the unanswerable questions U (target >= 90 %) and the *false refusal rate* on the
answerable ones A (target <= 10 %). Both targets must hold.

*Statement used for each metric.* The 95 % two-sided Wilson interval is reported; for a target on one
side it is read one-sidedly (the lower bound against 90 % for correct refusals, the upper bound against
10 % for false refusals), which is a one-sided 97.5 % bound. The two metrics are in different samples and
the requirement is that both hold (an intersection of two tests), so no further correction is applied;
the risk that one of them fails by chance is stated in the tables below.

*Assumptions, and where they do not hold.* The interval treats the questions as independent draws from
one population. Here (1) the questions are written from fact tables, many in English-Russian twins of the
same fact, so they are clustered: with two questions per fact the design effect is up to 2, and with the
mix actually present it is taken as 1.3 for planning (100 questions then carry the information of about
77); a cluster-aware interval (`stats.cluster_bootstrap`, clusters = a fact) is reported beside the plain
one and the number of clusters is printed; (2) the population is this synthetic corpus, not a user's
documents, so the interval says nothing about another index (that is what `rag calibrate` is for);
(3) the final set is drawn after the method is frozen, from material not used in development, so the
draws are independent of the fitting. Per-kind rates (near miss, out of scope, partial) are reported as
description and are not tested.

**No enlarging after looking.** The sizes below are fixed before the final set is written. After the
final set has been read nothing is added to it, and a miss is not repaired by more questions: the next
attempt is a new, separately sealed set. A two-stage design (a first part read, then a second part if the
result is unclear) is possible only if it is written into an ADR *before* any read, with the error rate
split between the stages, which costs power; it is not planned.

*Sizes (U = unanswerable, A = answerable; "reuse" = existing questions, once reviewed, used as development
material).*

| Option | Part | U | A | New | Reuse | Purpose |
|---|---|---:|---:|---:|---:|---|
| **440 (minimum)** | development | 61 | 75 | 40 | 96 | WP1 diagnosis; 61 U allow about 20 of each of three kinds |
| | calibration | 60 | 90 | 150 | 0 | place the threshold; SE of the 10 % quantile of A is 3.2 points at 90 |
| | final | 100 | 150 | 250 | 0 | the single read |
| | **total new** | | | **440** | | 40 + 150 + 250 |
| **610 (recommended)** | development | 81 | 75 | 60 | 96 | as above, with more near misses |
| | calibration | 80 | 120 | 200 | 0 | SE of the quantile 2.7 points |
| | final | 150 | 200 | 350 | 0 | the single read |
| | **total new** | | | **610** | | 60 + 200 + 350 |
| **about 900 (`GATE_PLAN.md`)** | development | 100 | 150 | 154 | 96 | |
| | calibration | 100 | 150 | 250 | 0 | SE 2.4 points at 150 |
| | final | 200 | 300 | 500 | 0 | the single read |
| | **total new** | | | **about 904** | | 154 + 250 + 500 |

*What the final part can say*, exact binomial, independent draws (before the clustering penalty). "Point"
= the chance that the point estimate reaches the target; "interval" = the chance that the one-sided
bound clears it. Rows: the true rate of the gate; both samples are independent, so the joint chance is the
product.

| Final part (U / A) | Correct refusals: refusals needed for point / interval | False refusals: refusals allowed for point / interval |
|---|---|---|
| 100 / 150 | 90 (90.0 %) / 96 (96.0 %) | 15 (10.0 %) / 7 (4.7 %) |
| 150 / 200 | 135 / 143 (95.3 %) | 20 / 11 (5.5 %) |
| 200 / 300 | 180 / 189 (94.5 %) | 30 / 19 (6.3 %) |

| True rates (correct refusal / false refusal) | 100 / 150: point, interval | 150 / 200: point, interval | 200 / 300: point, interval |
|---|---|---|---|
| 96 % / 4 % | 1.00, 0.47 | 1.00, 0.67 | 1.00, 0.88 |
| 94 % / 6 % | 0.94, 0.09 | 0.97, 0.15 | 0.99, 0.30 |
| 92 % / 8 % | 0.70, 0.01 | 0.75, 0.01 | 0.80, 0.02 |
| 90 % / 10 % (exactly at the targets) | 0.33, 0.00 | 0.32, 0.00 | 0.31, 0.00 |
| 88 % / 12 % (below both) | 0.09, 0.00 | 0.06, 0.00 | 0.04, 0.00 |

Reading: a point-estimate rule passes about a third of the time for a gate that sits exactly at the
targets and 4 to 9 % of the time for one that misses both by two points, whatever the size; the size
decides how often the *interval* can clear: at a true 96 % / 4 % it does 47 %, 67 % and 88 % of the time
for the three options, and at 94 % / 6 % only 9 %, 15 % and 30 %. With the clustering penalty these
chances are lower. So the options buy different things: the minimum can show that a very good gate (about
96 % / 4 %) reached the targets, but a gate at 94 % / 6 % will rarely have an interval that clears (9 to
30 %, at any of the sizes); a result "reached the target, interval does not clear it" is then the expected
outcome and is reported as that. The recommended size buys better odds and a narrower interval (half-width
about 5 points at 150 U near 90 %, and 3 to 4 at 200 A near 5 %). This is the reason to choose, together with the owner's
review time; the 700 of the earlier draft was only a budget guess and is not a requirement.

Review time is an assumption of 60 questions an hour (about 7, 10 and 15 hours for 440, 610 and 904
questions); the 25-question batch gives the measured speed.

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
  with `review_kit.py apply`). It is **blind**: the audit's verdicts and the decisions I propose are kept
  in `review_batch_01_machine.md`, to be opened after deciding, so that they cannot anchor the reviewer;
  all rows are unreviewed until a person decides.
- Baseline retrieval reproduced exactly (hard v2 dev, 53 questions, 0 differences in three modes).
- The unstable test (`test_the_latency_of_a_question_does_not_include_the_pacing_wait`) failed once under
  load with a total wait of 2.97 s against a threshold of 3.0 s. Cause: the pacer waits for the interval
  minus the time the previous request took, so on a slower or busier machine the total wait shrinks; the
  test read the real clock. It now runs the pacer and the question stopwatch on one virtual clock, asserts
  the exact total wait (0.3 s for every request after the first) and a latency of zero; moving the pacing
  inside a question's clock makes it fail.

## 7. What needs the owner

1. Decide the 25 questions of `review_batch_01.md` and tell me how long it took (it sets the data plan).
2. After checking the calculation (section 4) and the pilot, choose the data option (or give a review budget) and the release rule of section 2 A.
3. Provide memory for the blocked jobs (section 5), another machine for Ollama, or a hosted key.
4. Review time for the new calibration and final sets.
5. Disk is 97 % full (5.3 GB free).

## 8. Remaining work to v0.2.0

Review of the queue pull request, then, independent of the owner: nothing else is open that fits this
machine. Waiting for the owner or for memory: soak with the queue; reviewed dataset version 3; WP0 data
of the chosen option; WP1 to WP4 of the gate plan; the Ollama run; release notes that say what was met,
which targets were reached by the point estimate, whether the interval cleared them, and what was not. Quality is **not accepted** until the final set says otherwise.
