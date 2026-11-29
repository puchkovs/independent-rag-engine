# Verifying a real language model

Nothing in the test suite or in the published metrics comes from a real chat model: the pipeline
has been exercised with scripted and stub models only. This page says what is needed to measure a
real one and how, so the run is reproducible on another machine.

## State on the reference machine (2026-11-28)

8 GiB RAM, 4 cores, no GPU; about 3.2 GiB available and no free swap with the usual desktop load.
`qwen3.5:4b` (3.1 GiB on disk) is installed in the local Ollama. The memory gate of
`eval/scripts/llm_smoke.py` needs the model size plus 1 GiB headroom and 0.5 GiB free swap, and
refused the run (`need 4.1 GiB, available 3.23 GiB, swap free 0`). The gate is deliberately not
weakened, and no process was stopped to make room. The 9B model is not run on this machine.

## Requirements

| item | requirement |
|---|---|
| memory | available RAM ≥ model size + 1 GiB, free swap ≥ 0.5 GiB (gate); in practice 8 GiB machine with nothing else heavy running, or 16 GiB |
| model | `qwen3.5:4b` through Ollama (`ollama pull qwen3.5:4b`), or any OpenAI-compatible endpoint served by the owner |
| embeddings | the E5 ONNX model directory used by the other evaluations |
| time | about 50 questions × 20–60 s on CPU: under an hour |

## Steps

```bash
# 1. the gate only: loads nothing, exits with a refusal report if memory is short
uv run python eval/scripts/llm_smoke.py --model qwen3.5:4b --context-window 4096

# 2. the opt-in integration tests against the real model
RAG_TEST_OLLAMA_CHAT_MODEL=qwen3.5:4b uv run pytest tests/external -m external

# 3. the measured end-to-end run over the mini dataset
uv run python eval/scripts/generation_eval.py --embed-dir <e5 dir> --llm ollama \
    --model qwen3.5:4b --include-unreviewed --output eval_runs/generation_qwen35_4b.json
```

The report's `quality` block holds answer correctness and completeness (match against the reference
facts), faithfulness, hallucination rate and citation precision/recall (claims checked by the
lexical judge), the answered/refused matrix, latency p50/p95/max and token counts. Record peak RSS
of the Ollama process separately (`/usr/bin/time -v` or `ps`), since it runs outside Python.

## Reading the result

- The lexical judge is a screen, not an entailment check, and no judge is calibrated against
  people. Faithfulness and hallucination figures are therefore indicative until a judge has been
  compared with a human sample (`calibrate_judge`: agreement ≥ 90 %, κ ≥ 0.8). The judge model
  should not be the model that wrote the answers.
- Labels are unreviewed (`DATASET_REVIEW.md`); report results as exploratory until they are.
- A real run is a separate result from the stub run; the stub only tests the wiring.

## End-to-end through a hosted OpenAI-compatible provider

`eval/scripts/llm_e2e.py` runs the whole pipeline against a real chat provider (Groq or any
OpenAI-compatible endpoint) and checks ingestion, retrieval, generation with citation validation,
refusal on insufficient evidence, streaming, cancellation, and three provider failures (a wrong key,
an unknown model, an unreachable server). It runs in one event loop and **always writes its report**:
if a stage or the shutdown fails, the failure (type, message, no key) is recorded in the report, the
exit code is 1, and the lines of the questions already asked are kept. The report has one line per
question (status, error code and stage, attempts, prompt and completion tokens, warnings, stage
times, answer length; never the text).

First real run (Groq, `openai/gpt-oss-20b`, 2026-11-29): the key was valid and the first question was
answered with a citation, then every later question failed with `E_RESOURCE_GATE` at retrieval and the
process ended with `RuntimeError: Event loop is closed`. Both were product defects, not provider
problems: a released in-process embedder could never be used again, and the HTTP client's pooled
connection outlived the loop that had opened it. Both are fixed and covered by regression tests
(`tests/contract/test_onnx_release.py`, `tests/integration/test_http_event_loops.py`, against a real
local HTTP server); the first `E_DEGENERATE_ANSWER` was a reasoning model spending its whole 256-token
allowance on hidden thought, handled by a larger allowance on the retry. The run has to be repeated.

Second real run (commit aa2c900, same model, `--max-new-tokens 1024`; figures as reported by the owner, the
report file was not produced): 18 of 18 documents indexed, repeated retrieval works, no `E_RESOURCE_GATE`,
answers with citations and `insufficient_evidence` obtained; also `E_DEGENERATE_ANSWER`,
`E_CITATION_INVALID` and many `E_RATE_LIMITED` that the retries did not survive; the memory watchdog stopped
the process at the end, before any report was written; some error answers said `llm_called=false` although
the provider had been called. What was done about each, and what is still unknown:

| Finding | Cause found | Change | Still unknown |
|---|---|---|---|
| `E_RATE_LIMITED` beyond the retries | fixed 0.5 s / 1 s backoff, the provider's `Retry-After` ignored; the free plan of `openai/gpt-oss-20b` allows 30 requests and 8K tokens a minute (Groq documentation, read 2026-11-29; the owner's own limits page governs) while a prompt is about 1.3K tokens (offline measurement with the heuristic counter) plus the 1024 allowance | `Retry-After` / reset headers honoured as a floor with jitter, capped by `max_retry_wait_s` and the deadline; the script paces by tokens and requests per minute and stops asking after 3 rate-limited questions in a row | whether Groq counts the requested `max_tokens` against the limit before the answer is produced; the pacer assumes it does |
| `llm_called=false` on errors | the failure path built its diagnostics without the generator's counters | attempts, tokens and one note per attempt travel with the error | none |
| watchdog stop, no report | the script wrote one file at the very end; its three error cases each opened a scope that left the ONNX session resident | the report is rewritten after every case and by the watchdog itself; closing a scope releases the model; resource samples per stage | the real-model memory curve was **not measured**: this machine had 1.4 GiB available, the gate (2.2 GiB) refused, and nothing was loosened |
| `E_DEGENERATE_ANSWER` | not determinable without the replies (the report did not exist); known contributors: hidden reasoning spending the allowance (handled), terse answers under `min_answer_chars` | each failure now records, per attempt, the finish reason, reply length and output tokens, and, for an unverified reply, its excerpt | which of the causes dominates on GPT-OSS |
| `E_CITATION_INVALID` | not determinable; the validator accepts only `[E<n>]` | the report classifies the form a rejected reply used (`[E1, E2]`, full-width brackets, `(E1)`, bare `E1`); validation is **unchanged** | whether GPT-OSS cites in another form |

Next run (paced; put the owner's own limits in `--tokens-per-minute` / `--requests-per-minute`; the values
below stay under the free plan's 8K tokens and 30 requests a minute):

```bash
export GROQ_API_KEY=...        # supplied by the owner; read from the environment only
uv run python eval/scripts/llm_e2e.py --approved \
    --embed-dir data/models/multilingual-e5-small/<revision> \
    --base-url https://api.groq.com/openai/v1 --model openai/gpt-oss-20b --api-key-env GROQ_API_KEY \
    --max-new-tokens 1024 --tokens-per-minute 6000 --requests-per-minute 20 --min-interval-s 3 \
    --max-retries 2 --max-retry-wait-s 90 --stop-after-blocked 3 \
    --output eval_runs/llm_e2e_groq_round3.json
```

The report is rewritten after every case and question and holds RSS, free memory, swap, descriptors and threads
for every stage. Each case ends `PASS`, `FAIL` (the product was wrong), `BLOCKED` (a provider limit or a
refused resource gate stopped it: not judged, not a pass) or `INTERRUPTED` (the run was stopped during it);
the run passes only if it finished and every case passed. A run limited by the provider therefore ends with
`BLOCKED` cases and exit code 1: it reports what could not be judged instead of passing or failing it.

Rules the script enforces: it refuses to start without `--approved` (the owner agreed to use this
provider and its cost), refuses any corpus outside `eval/corpus` (public synthetic text only, nothing
private is ever sent), never prints or stores the key and asserts that the key is in none of its
output, and sends about 30 requests of at most `--max-new-tokens` (default 1024, a cap and not a spend; a reasoning
model needs room for its thought; the report gives the token totals).

**What a hosted provider does not show.** It checks the OpenAI-compatible adapter and the pipeline.
It says nothing about a local Ollama server (the native `/api/chat` adapter, `keep_alive`, the
memory behaviour of a resident model, the resource gate): the 4B model on this machine is still
unmeasured and needs the steps above. Hosted-model answers also say nothing about how a 4B model
will cite or refuse.

## If this machine is too small

1. Run the same three commands on another machine with the repository and the model files copied.
2. Or use an OpenAI-compatible endpoint the owner already pays for or hosts: the same script with
   `--llm openai_compat --base-url <url> --api-key-env <VARIABLE> --model <name>` (the key stays in
   the environment; the resource gate does not apply because nothing is loaded locally). The
   project does not sign up for or call paid services by itself; this needs the owner's agreement
   and an API key supplied through the environment.
