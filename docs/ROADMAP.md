# Roadmap after v0.1.0

v0.1.0 is an **Alpha**: the engine works and installs, and its quality is **not** accepted. Scope is
frozen for it; everything below is deliberately left for after the release. Each item says what is true
today, so that nothing open is read as done. Evidence for every status is in [TESTING.md](TESTING.md),
[BASELINE_V2.md](BASELINE_V2.md), [LLM_VERIFICATION.md](LLM_VERIFICATION.md) and [RELEASE.md](RELEASE.md).

| # | Item | Today | Next step |
|---|---|---|---|
| 1 | Human review of the evaluation datasets | none of the 185 questions of version 2 is reviewed (automatic audit: 170 correct, 15 doubtful, 0 incorrect); the 100-reviewed-questions criterion is unmet; no judge is calibrated | review through [DATASET_REVIEW.md](DATASET_REVIEW.md) and apply the decisions as dataset version 3 |
| 2 | Quality of the sufficiency gate | 72.5 % correct refusals at 4.2 % false refusals on an independent held-out set with the reranker (32.5 % with dense alone); targets 90 % and 10 % | the plan in [GATE_PLAN.md](GATE_PLAN.md): separate development, calibration and sealed final sets |
| 3 | Local Ollama end to end | never run: the 4B model needs 4.1 GiB and the reference machine had 3.2 GiB free; a hosted result does not stand in for it | run [LLM_VERIFICATION.md](LLM_VERIFICATION.md) on a machine with the memory |
| 4 | SQLite storage size | the database is 5.6x the source text without vectors (target about 3x) | the slimmer layout of [ADR 0022](adr/0022-slimmer-storage.md), with a forward migration |
| 5 | Reranker cost | a reranked search takes about 2.6 s at p50 and the process peaks at 2.4 GiB (dense alone: about 15 ms, 1.5 GiB); it stays optional | a lighter model or batching; measure on reviewed data first |
| 6 | Concurrent searches | **in progress for 0.2.0** (not released): a bounded queue in front of the embedder (`embedding/bounded.py`); measured on the real model, 3 simultaneous queries are all served, 12 give 9 served and 3 bounded refusals. Still to do: the hard soak with the queue ([V0_2_PLAN.md](V0_2_PLAN.md), B) | repeat the hard soak; decide whether the reranker needs the same queue |
| 7 | Answer prompt and citation format | TD-1 to TD-4 of [RELEASE.md](RELEASE.md): correct terse answers fall under the 20-character floor; the model sometimes writes `【E1】`; a retry costs a generation | a second prompt version and a citation hint, decided on measured data; the floor and the strict check are not to be relaxed to improve a metric |
| 8 | Wider LLM evidence | one hosted model (`openai/gpt-oss-20b` via Groq), 14 questions, lexical judge, uncalibrated gate | more models and providers, more questions, a semantic or human judge |
| 9 | Platforms | Linux and Python 3.12 / 3.13 in CI; macOS not verified | add macOS to CI |
| 10 | Further studies | none planned inside v0.1.0 | chunking and retrieval experiments only once the labels are reviewed |

Not planned for v0.1.0, and not claimed: a service that serves many users at once, GPU support, ANN
indexes, an MCP server (the ports allow all of them to be added later without touching the core).
