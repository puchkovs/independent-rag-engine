# Release checklist

No release has been cut. This page lists what is ready, what a release needs, and the decisions
that belong to the owner. Nothing here tags, publishes or licenses anything.

## Ready

| Item | Evidence |
|---|---|
| Quality gates | ruff, format, mypy (strict), import contracts, tests on Python 3.12 and 3.13 in CI |
| Reproducible install | `uv.lock` checked in CI; the Docker image installs from hashes |
| Docker image | `Dockerfile`, `scripts/docker_smoke.sh`, a CI job; about 80 MB |
| Package | `scripts/package_smoke.sh` in CI |
| Backup and restore | `rag backup`, `rag verify`, `rag restore`; the drill is a test; runbook in [OPERATIONS.md](OPERATIONS.md) |
| Dependency audit | `pip-audit` and a licence check in CI; no forbidden licences ([THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md)) |
| SBOM | `sbom.cdx.json` (CycloneDX 1.5), checked against the lock file in CI |
| Secret scan | gitleaks in CI |
| API contract | `docs/openapi.json`, compared in the tests |
| Documentation | README, architecture, API, CLI, operations, evaluation, testing, ADRs, security policy, provenance |

## Blockers for v0.1.0 Alpha (2026-11-28)

An Alpha is a statement that the engine works and is installable, not that its quality is proven.
Nothing technical stops the tag; what stops a *quality claim* is below, and the release notes must
carry the open items as known limitations.

**Needed from the owner before the tag** (none is technical):

1. The decision to tag `v0.1.0` and to call it an Alpha / pre-release, and to publish (repository
   visibility, description, topics, whether to publish the image or the package).
2. A read of the open items below, so the release notes say exactly what is and is not proven.

**Open criteria, none closed and none weakened** (they block claims, not the tag):

| # | Item | State |
|---|---|---|
| 1 | Sufficiency gate quality | 72.5 % correct refusals at 4.2 % false refusals on an independent held-out set, with the reranker; 32.5 % with dense alone; targets 90 % and 10 % ([EVALUATION.md](EVALUATION.md), [AUDIT.md](AUDIT.md)); the plan to reach it is [GATE_PLAN.md](GATE_PLAN.md). A user can calibrate their own gate (`rag calibrate`, [CALIBRATION.md](CALIBRATION.md)); until then it is open and says so |
| 2 | Real language model | **hosted: passed on one model.** `openai/gpt-oss-20b` through Groq, 2026-11-29, commit 6114eac: 11 of 11 cases and 14 of 14 questions passed, no error and no rate limit, peak RSS 1175 MiB ([LLM_VERIFICATION.md](LLM_VERIFICATION.md)); limits: 14 questions, unreviewed labels, a lexical judge, an uncalibrated gate; it proves nothing for other models or providers. **Local Ollama: not run** (the 4B model needs 4.1 GiB, 3.2 available; memory gate); a hosted run does not show that Ollama works |
| 3 | Human review of labels | none of the 185 questions of version 2 is reviewed (170 correct, 15 doubtful and 0 incorrect by the automatic audit); the 100-reviewed-questions criterion is unmet and no judge is calibrated; the page is `eval_runs/review_kit/review_kit.html` ([DATASET_REVIEW.md](DATASET_REVIEW.md)) |
| 4 | Retrieval baseline | measured on version 2 for dense, hybrid and lexical ([BASELINE_V2.md](BASELINE_V2.md)); **reranking on version 2 not measured** (resource gate: 3.5 GiB needed; 3.4 GiB was the best available on 2026-11-29, so the run was refused again); version 1 figures stand and are marked as such. The command is `eval/scripts/rerank_bakeoff.py --dataset eval/datasets/retrieval_hard_v2.json --include-unreviewed --split dev` (dense, hybrid, each with and without the reranker; the held-out split is not read) |
| 5 | Soak | one hour of search passed. The hard variant ran once (10 min, 3 clients, concurrent indexing): all criteria met except file descriptors, which exposed a leak that is now fixed; the full re-run with indexing needs 3.7 GiB free: stopped twice by the memory watchdog, and refused by the gate on 2026-11-29 (3.4 GiB available); the leak fix is covered by a regression test, but the long run is **not repeated** ([TESTING.md](TESTING.md)) |
| 6 | Database size | 5.6× the source text without vectors against about 3×; migration planned after the release ([ADR 0022](adr/0022-slimmer-storage.md)); say so in the release notes |
| 7 | Platforms | Linux and Python 3.12 / 3.13 verified in CI; macOS not verified |
| 8 | Final release audit | **not done**: a last read of requirements against the code, the open items above and the technical debt, on the exact commit that would be tagged; it can only be done after the owner's decisions and after items 4 and 5 are closed or accepted as limitations |
| 9 | Release engineering | **not done**: version, changelog date, notices, Docker / package / soak on the exact commit, tag, GitHub release with wheel, SBOM and notices (steps below). Nothing was tagged or published; the version stays `0.0.1` |

## Technical debt carried into the release notes

Confirmed by real replies of `openai/gpt-oss-20b` (round 4); none is fixed, on purpose: the answer
prompt `answer.v1`, the 20-character floor (NFR-08) and the strict `[E<n>]` citation check stay as they
are, and are not to be changed to improve a metric.

| # | Debt | Evidence | Cost | Possible ways out (owner's decision) |
|---|---|---|---|---|
| TD-1 | The floor of 20 characters (markers excluded) rejects correct terse answers, while the pinned prompt says "keep the answer short and direct" | `en-k2`: `HTTP status 429. [E1]` (16 characters); `en-p1`: `14 days【E1】` (11) | one retry (a hint asks for a complete sentence) | a second prompt version asking for a full sentence; or a lower floor; or keep |
| TD-2 | The model writes citations as `【E1】`, which the validator does not read, so the reply "cites nothing" and is retried | `en-k1`, `en-k4`, `en-p1` (3 of 14 questions, 3 of the 4 retried replies) | one retry at temperature 0.3, no hint | a prompt line naming the exact marker; or a retry hint for citation failures; or accepting the form (a validator change: only with evidence it is safe) |
| TD-3 | A retry costs a whole generation: in round 4 four retries were 4 of 24 provider calls and about 23 % of the question tokens (about 3.9K of 17.0K) | the report's attempt notes | latency and tokens | follows from TD-1 and TD-2 |
| TD-4 | The live check's pacing reserves prompt + 1024 tokens per request; a request costs about 1K | 456 s waited for 17 requests | a run takes about 8 minutes longer than needed | settle reservations earlier or reserve the observed completion; only a convenience |

## Decisions for the owner

- **Licence.** MIT (`LICENSE`, `pyproject.toml` and the README agree). Dependency licences are
  listed in `THIRD_PARTY_NOTICES.md`.
- **Version and tag.** The package says `0.0.1`. Whether the first release is `v0.1.0` and whether
  it is called a pre-release is the owner's call.
- **Publication.** Making the repository public, publishing the image or the package, and the
  repository's description and topics.
- **Review of the datasets** (`docs/DATASET_REVIEW.md`), which is what would make the evaluation
  numbers more than exploratory.

### Version: a recommendation, not a choice

- **Licence.** Decided by the owner (MIT). The model weights have their own licences and are not
  part of the repository.
- **Version.** Because the quality criteria are open (gate, real model, reviewed labels), `0.1.0`
  described as a pre-release fits better than `1.0.0`.

## Steps once those are decided

1. Merge everything; `main` green.
2. Set the version in `src/rag_engine/__init__.py`, move `CHANGELOG.md`'s Unreleased section under
   the version and date.
3. Regenerate the notices (`scripts/generate_notices.py`); the `LICENSE` file is already in place.
4. Run the Docker, package and soak checks on the exact commit.
5. Tag, create the GitHub release with the wheel, the SBOM and the notices attached.
6. Publish the image or the package only if the owner chose to.
