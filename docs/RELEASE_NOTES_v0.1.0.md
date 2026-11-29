# Independent RAG Engine v0.1.0 (Alpha, pre-release)

A modular, local-first retrieval-augmented generation engine: it indexes your documents into one SQLite
file, searches them, and answers with citations, or says it cannot. This is an **Alpha**. It works and
installs; its quality is **not accepted**, and these notes list what is and is not established.

## What is in it

- **Ingestion**: Markdown, HTML, text, PDF and DOCX; structure-aware chunking; change detection, versions,
  de-duplication; an isolated parser worker.
- **Retrieval**: dense (default), lexical (BM25 with a Russian and English analyzer) and hybrid; an
  optional cross-encoder reranker; a sufficiency gate that refuses weak evidence.
- **Answers**: a numbered evidence context, a cited answer, refusal when the evidence does not contain the
  answer, strict citation checks (a citation of evidence the model was not given is rejected), streaming,
  timeouts, bounded retries that honour a provider's rate limit, a circuit breaker.
- **Interfaces**: the `rag` command line, an HTTP API with OpenAPI and bearer tokens (extra `api`), a Docker
  image, backup, restore and integrity checks.
- **Engineering**: hexagonal modular monolith with import contracts enforced in CI; strict typing; 2250+
  tests that need no model and no network; deterministic fakes in `rag_engine.testing`; an evaluation
  toolbox with reproducible reports.

## Install

Download the wheel from this release and check it against `SHA256SUMS`:

```bash
sha256sum -c SHA256SUMS
uv tool install "independent_rag_engine-0.1.0-py3-none-any.whl[api,onnx]"
rag --version && rag init --dir ~/rag-workspace
```

Python 3.12 or 3.13. Extras: `api`, `onnx` (in-process embeddings; model files are provisioned by you, see
`rag.example.toml`), `pdf`, `docx`, `tokenizers`. Nothing is downloaded automatically and nothing is
sent anywhere unless you configure a hosted model. The package is **not** on PyPI and there is no image on
a registry; build the image from the source archive (`docs/OPERATIONS.md`).

## What was measured

All evaluation labels are **unreviewed** (drafted with an AI language model and audited automatically), so
every quality figure is exploratory.

| Area | Result | Where |
|---|---|---|
| Retrieval, hard set v2, dense | hit@5 0.925 (dev) / 0.948 (test), nDCG@10 0.826 / 0.859; hybrid is worse, lexical alone worse still | `docs/BASELINE_V2.md` |
| Reranker, hard dev v2 (optional) | nDCG@10 0.826 to 0.994 (dense), 0.625 to 0.994 (hybrid), at about 2.6 s a search (dense alone about 15 ms) and a 2.4 GiB peak | `docs/BASELINE_V2.md` |
| Sufficiency gate | 72.5 % correct refusals at 4.2 % false refusals on held-out data with the reranker (32.5 % with dense alone); targets 90 % and 10 % are **not met** | `docs/EVALUATION.md` |
| Real language model, hosted | `openai/gpt-oss-20b` through Groq, 14 questions, 14 of 14 as expected, no error; peak RSS 1175 MiB | `docs/LLM_VERIFICATION.md` |
| Hard soak (10 min, 3 clients, concurrent re-indexing) | all eight criteria passed: RSS +0.17 %, descriptors 18 to 20, WAL 1.7 MiB, clean stop | `docs/TESTING.md` |
| Memory | about 1.5 GiB peak to ingest and search with the embedding model; 1.16 GiB serving | `docs/BASELINE_V2.md` |

## Known limitations

- **The sufficiency gate misses its targets** (72.5 % against 90 % correct refusals); an uncalibrated gate
  lets weak evidence through to the model. `rag calibrate` teaches it your own documents.
- **No label has been reviewed by a person**, and the judge is lexical, so faithfulness and citation
  figures are not a semantic or human evaluation.
- **One hosted model on 14 questions** is the whole real-model evidence. It says nothing for other models or
  providers, and a **local Ollama model has never been run end to end** (the reference machine lacked the
  memory).
- **Concurrent searches are limited**: the embedder serves one query at a time. Of three simultaneous
  searches one was served and two got a retryable `503 E_RESOURCE_GATE` with `Retry-After: 1` (hard soak).
- **The model may be retried**: replies under 20 characters of text (a correct terse answer included) or
  citing in a form other than `[E1]` (for example `【E1】`) are rejected and generated again, which cost
  about 23 % of the tokens in the hosted run. The prompt and the check are unchanged on purpose
  (`docs/RELEASE.md`, TD-1 to TD-4).
- The database is about 5.6 times the source text without vectors (target about 3 times).
- The reranker costs about 2.6 s a search and 2.4 GiB, so it is off by default.
- Linux and Python 3.12 / 3.13 are verified in CI; macOS is not.

## After v0.1.0

Human dataset review, a better sufficiency gate, a local Ollama run, a slimmer SQLite layout, a cheaper
reranker, a bounded queue for concurrent searches, prompt and citation-format work, wider model evidence:
see `docs/ROADMAP.md`.

## Licence

MIT. Third-party licences are in `THIRD_PARTY_NOTICES.md`, the software bill of materials is
`sbom.cdx.json` (CycloneDX 1.5), and the provenance of code, data and models is in `PROVENANCE.md`.
