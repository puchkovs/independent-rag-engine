# Release checklist

State of the **v0.1.0 Alpha** release: what is ready, what is open and carried as a known
limitation, and what the release does and does not include. The release is a GitHub **pre-release**:
the repository's visibility is unchanged and nothing is published to PyPI or a container registry.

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

## Open items at v0.1.0 Alpha (2026-11-29)

An Alpha is a statement that the engine works and is installable, not that its quality is proven.
The owner decided to tag `v0.1.0` as a pre-release; the items below are not closed and are carried in
the release notes as known limitations. Each moves to the [post-release roadmap](ROADMAP.md); none was
marked passed to make the release possible.

**Open criteria, none closed and none weakened** (they block claims, not the tag):

| # | Item | State |
|---|---|---|
| 1 | Sufficiency gate quality | 72.5 % correct refusals at 4.2 % false refusals on an independent held-out set, with the reranker; 32.5 % with dense alone; targets 90 % and 10 % ([EVALUATION.md](EVALUATION.md), [AUDIT.md](AUDIT.md)); the plan to reach it is [GATE_PLAN.md](GATE_PLAN.md). A user can calibrate their own gate (`rag calibrate`, [CALIBRATION.md](CALIBRATION.md)); until then it is open and says so |
| 2 | Real language model | **hosted: passed on one model.** `openai/gpt-oss-20b` through Groq, 2026-11-29, commit 6114eac: 11 of 11 cases and 14 of 14 questions passed, no error and no rate limit, peak RSS 1175 MiB ([LLM_VERIFICATION.md](LLM_VERIFICATION.md)); limits: 14 questions, unreviewed labels, a lexical judge, an uncalibrated gate; it proves nothing for other models or providers. **Local Ollama: not run** (the 4B model needs 4.1 GiB, 3.2 available; memory gate); a hosted run does not show that Ollama works |
| 3 | Human review of labels | none of the 185 questions of version 2 is reviewed (170 correct, 15 doubtful and 0 incorrect by the automatic audit); the 100-reviewed-questions criterion is unmet and no judge is calibrated; the page is `eval_runs/review_kit/review_kit.html` ([DATASET_REVIEW.md](DATASET_REVIEW.md)) |
| 4 | Retrieval baseline | measured on version 2 for dense, hybrid and lexical, and for dense and hybrid with and without the reranker on the hard dev split ([BASELINE_V2.md](BASELINE_V2.md)): the reranker lifts nDCG@10 from 0.826 to 0.994 (dense) and from 0.625 to 0.994 (hybrid) at about 2.6 s a search and a 2.4 GiB peak, on 53 unreviewed questions of a small set. **Dense stays the default, the reranker optional.** Mini v2 reranking was not run (saturated) |
| 5 | Soak | one hour of search passed; the hard variant (10 min, 3 clients, concurrent indexing) was repeated after the descriptor-leak fix on 2026-11-29 and **all eight criteria passed** (RSS +0.17 %, descriptors 18 to 20, threads 13, WAL 1.7 MiB, 8 of 8 re-indexings, clean stop). Of 360 requests 120 were served and **240 were refused with the retryable `503 E_RESOURCE_GATE`**: the embedder serves one query at a time ([TESTING.md](TESTING.md)) |
| 6 | Database size | 5.6× the source text without vectors against about 3×; migration planned after the release ([ADR 0022](adr/0022-slimmer-storage.md)); say so in the release notes |
| 7 | Platforms | Linux and Python 3.12 / 3.13 verified in CI; macOS not verified |
| 8 | Final release audit | done once, for this release, as the verification pass of the steps below; it is not a quality audit and does not close items 1 to 4 |
| 9 | Release engineering | version `0.1.0`, wheel, source distribution, SHA256 checksums, SBOM, notices and release notes are the artifacts of the GitHub pre-release |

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

## Decisions taken

- **Licence.** MIT (`LICENSE`, `pyproject.toml` and the README agree). Dependency licences are listed in
  `THIRD_PARTY_NOTICES.md`. The model weights have their own licences and are not part of the repository.
- **Version.** `0.1.0`, described as an Alpha / pre-release because the quality criteria above are open.
- **Publication.** A GitHub pre-release with the wheel, the source distribution, checksums, the SBOM and
  the notices. The repository's visibility is unchanged; nothing goes to PyPI or a container registry.

## Release steps

1. Merge everything; `main` green. *(done)*
2. Set the version in `src/rag_engine/__init__.py`; move `CHANGELOG.md`'s Unreleased section under
   the version and date. *(done)*
3. Regenerate the notices and SBOM (`scripts/generate_notices.py`). *(done; checked by CI)*
4. Run the package smoke test on the exact commit (`scripts/package_smoke.sh`: build, install the wheel
   into an empty environment, run the command). *(done)*
5. Tag `v0.1.0` (annotated) on the merge commit and create the GitHub pre-release with the artifacts.
