# Verifying a real language model

The test suite uses scripted and stub models. Two real checks exist: a **hosted** run (done on
2026-11-29, one model through one provider, see "Fourth real run" below) and a **local** run through
Ollama (**not done**: the memory gate refused it). This page says what is needed to measure a local
model and how, so the run is reproducible on another machine. A hosted result is not a local one.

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

Third real run (commit 5200664, paced at 7000 tokens and 25 requests a minute, 3 s apart; report
`eval_runs/llm_e2e_groq.json`, state `completed`): ingestion 18 of 18; 9 cases passed and 2 failed; 11 of 14
questions as expected (6 of 8 answerable answered with valid citations, 5 of 6 unanswerable refused);
streaming, cancellation and the three provider-failure cases passed; no 429, no resource refusal, nothing
blocked or interrupted; the watchdog did not trip (peak RSS 1177 MiB, lowest available memory 2468 MiB, RSS 421
MiB after cleanup). Pacing waited 217 s in total for 17 pipeline requests and 15191 tokens.

| Question | Outcome | What the report shows | Reading |
|---|---|---|---|
| `en-k2` ("HTTP status for exceeding the rate limit?", reference `HTTP status 429.`) | `E_DEGENERATE_ANSWER` | both attempts `finish=stop`, `chars=21`, 70-89 output tokens | 21 characters is the length of `HTTP status 429. [E1]`; without the marker that is 16 characters, under the floor of 20. Consistent with a correct terse reply; the text itself was not saved (see below) |
| `en-p1` ("how long do we keep nightly copies?", reference `14 days.`) | `E_DEGENERATE_ANSWER`, then `E_PROVIDER_TIMEOUT` | first attempt `chars=11`; second attempt timed out after 5.0 s | an 11-character reply is at most a few words; same reading as above; the second call never connected |
| `en-n3` (unanswerable) | `E_PROVIDER_TIMEOUT` | 5.0 s, no attempt completed, 0 tokens | the same timeout; the question itself was never judged |

`en-k1` and `en-k4` also needed a second attempt before passing (1634 and 1632 prompt tokens: two calls); their
notes were lost by a defect (a retried success dropped them), now fixed, so *why* they were retried is not
recorded. That is a diagnostic gap, not a finding.

**Confirmed.** (1) The pinned system prompt says "keep the answer short and direct" while `min_answer_chars` is
20 characters of text without markers: a correct terse reply is degenerate by the rule as specified. Two of
the three failures, and probably the retries of two more questions, come from this conflict. The floor was
**not** lowered (it is a requirement, NFR-08) and the pinned prompt was not changed; the retry now asks for a
complete sentence, which costs a request per terse answer but never accepts a short one. The choice between
this, lowering the floor and a second prompt version belongs to the owner (see the report to the owner).
(2) The two timeouts of 5.0 s are the connection timeout, which was fixed at 5 s: it is the only 5-second
timeout in the client (the request timeout was 120 s). The adapters keep no connection alive (needed so no
connection outlives its event loop), so every request makes a new TCP and TLS handshake, which makes a
slow handshake on a loaded machine visible. A connection timeout sends nothing, so it is now retried
(bounded by `max_retries`) and `[llm] connect_timeout_s` (default 10 s; the live check uses 15) sets it; a
read timeout is still never repeated. Why the handshake took over 5 s was not measured. (3) The latency
percentiles (p95 55.8 s) included the pacing waits and were wrong; a question's latency (about 0.4-5.5 s) no
longer contains them.

**Not confirmed.** `E_CITATION_INVALID` did not occur in this run, so the cause of the earlier ones remains
unknown (their texts were not saved); the validator accepts only `[E<n>]` and is unchanged. Whether the
lexical judge's 1.0 values mean anything beyond the six answered questions: they are conditional on a reply
that exists (6 answered, 5 refused, 3 errors); the report now also gives the rates over all 14 questions
(`end_to_end`: coverage 11/14, error rate 3/14, success 11/14, fully-correct answerable 6/8 at best), and the
judge is lexical, not a semantic or human evaluation.

What the report could not show, and now does: the text of a rejected reply (opt-in
`[answer] keep_rejected_text`, which the live check switches on), why a reply was degenerate
(`reason=short|sentinel_mix|repetition`, `plain=<characters>`), the phase of a timeout, and every call, retry,
429 and wait counted where they happen (`numbers.provider`).

### Fourth real run: the hosted check passed (2026-11-29)

The command that produced it (the key stays in the owner's environment; the report path is new each run):

```bash
uv run python eval/scripts/llm_e2e.py --approved --embed-dir data/models/multilingual-e5-small/<revision> \
    --base-url https://api.groq.com/openai/v1 --model openai/gpt-oss-20b --api-key-env GROQ_API_KEY \
    --max-new-tokens 1024 --tokens-per-minute 6000 --requests-per-minute 20 --min-interval-s 3 \
    --max-retries 2 --max-retry-wait-s 90 --connect-timeout-s 15 --stop-after-blocked 3 \
    --output eval_runs/llm_e2e_groq_round4.json
```

**Scope of what this proves.** The whole pipeline, as of commit 6114eac, worked end to end against the
hosted model **`openai/gpt-oss-20b` through Groq's OpenAI-compatible endpoint**, on the public synthetic
corpus `eval/corpus/mini_v1` (18 documents) and 14 questions of `retrieval-mini@v2` (8 answerable, 6
unanswerable). It says nothing about other models, other providers or a local Ollama server (the native
adapter, `keep_alive`, a resident model's memory, the resource gate with a model loaded). Limits of the
evaluation: 14 questions, labels all `unreviewed`, a lexical judge (not a semantic or human evaluation), and
an **uncalibrated** sufficiency gate (all 14 answers carry that warning, so weak evidence was not refused
before generation; the refusals came from the model).

Report `eval_runs/llm_e2e_groq_round4.json` (paced at 6000 tokens and 20 requests a minute, 3 s apart, 2
retries, 15 s connection timeout): state `completed`, `all_passed: true`, 11 of 11 cases and 14 of 14
questions `PASS` (8 of 8 answerable answered with valid citations, 6 of 6 unanswerable ended as
insufficient evidence); no error, no rate limit (0 of 24 calls), no connection timeout, no retry; streaming
and cancellation passed, as did the wrong-key, unknown-model and unreachable-server cases. Latency per
question p50 0.88 s, p95 3.26 s, maximum 6.59 s (pacing excluded). Resources: peak RSS 1175 MiB, lowest
available memory 2270 MiB (swap was already full before the run, 4095 MiB), descriptors 4 to 14 (10 at the
end), threads 6 to 13 (12 at the end), RSS 408 MiB at the end. The memory watchdog did not trip.

**The conditional metrics (1.0 on correctness, faithfulness, citation precision) hold for 14 questions
judged lexically; they are not a quality claim.** The rates over every question are in
`numbers.quality_exploratory.end_to_end`: coverage, success and fully-correct all 1.0, error rate 0.0.

**Accounting, cross-checked.** 24 provider calls = 18 generation attempts for the 14 questions (4 questions
needed a second attempt) + 1 stream + 1 cancelled stream + 1 request after the cancellation + 3
provider-failure cases (401, 404, no connection); retries 0, so the resilience layer added none. The 17036
tokens in `numbers.tokens_spent` of this report are the **14 questions only** (14586 prompt + 2450
completion, equal to the sum of the per-question lines); the streamed answer and the request after the
cancellation spent more and were not in that total (a defect of the script, fixed after this run: the report
now has `tokens_questions` and a `tokens_spent` that includes them; the cancelled stream's own tokens remain
unknown). Pacing waited 456 s in total: it reserves the prompt plus the 1024-token allowance for every request
(about 2.7K), while a request really cost about 1K, so a paced run takes longer than it must.

**The cost of the pinned prompt and the strict validator (TD-1, TD-2 in [RELEASE.md](RELEASE.md)).** Four
questions were rejected once and passed on the second attempt; the report holds the rejected replies:

| Question | Rejected first reply (excerpt) | Why | Second attempt |
|---|---|---|---|
| `en-k2` | `HTTP status 429. [E1]` (non-breaking spaces) | `reason=short`, 16 characters without the marker, floor 20 | 79 characters, passed |
| `en-p1` | `14 days【E1】` (narrow no-break space) | `reason=short`, 11 characters; and the marker is not `[E1]` | 63 characters, passed |
| `en-k1` | `Nightly backups are scheduled at 02:30 UTC【E1】, and in the Russian policy they are listed as 03:10 Moscow time【E2】.` | `E_CITATION_INVALID`: full-width brackets `【E1】` are not the marker `[E1]`, so the reply cites nothing | 52 characters, passed |
| `en-k4` | `LANTERN-GUEST changes its password every **Monday**【E1】` | `E_CITATION_INVALID`, the same marker form | 29 characters, passed |

So the rejections are real and reproducible on this model: two correct terse replies under the floor of 20
characters, and the model writing citations as `【E1】` (3 of the 4 retried replies). The validator was
**not** changed, the prompt `answer.v1` was not changed and the floor was not lowered, to keep the metrics
honest. The extra generation cost of the 4 retries: 4 more calls of 24, 4 more attempts of 18, about 605 of
2450 completion tokens (the rejected replies' own) and, as two-attempt totals, about 3.3K prompt tokens (half
of 1634 + 1679 + 1632 + 1631), together roughly 3.9K of the 17.0K tokens of the questions (23 %). The retry
hint (a complete sentence) was only sent after a too-short reply; the citation retries had no hint and passed
at temperature 0.3.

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
