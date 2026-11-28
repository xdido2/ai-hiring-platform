# ADR-0011: Hosted STT and TTS, not local speech inference

- **Date:** 2026-11-27
- **Status:** accepted; the streaming assumption in its Consequences is amended
  by [ADR-0012](0012-zehnmind-gateway-with-pause-chunked-stt-and-sentence-tts.md)
  (the provider has no streaming STT or TTS)

Supersedes the speech ruling in [../constraints.md](../constraints.md) ("speech
inference is one dedicated process") and the speech rows of
[../stack.md](../stack.md) §6.

## Context

The Phase 2 pack was designed against one hard constraint: an 8 GB M1 with a
~4.5 GB working budget and no CUDA ([../constraints.md](../constraints.md)). On
that budget the only affordable speech stack was local and quantized —
faster-whisper `base`/`small` int8 (400 MB-1 GB), Piper (80-150 MB), Silero VAD
(~2 MB) — which is why the design has a dedicated **speech process** owning the
models, reached by the API and the worker over Redis streams.

On **2026-11-27** that constraint changed by decision, not by measurement: the
team confirmed hosted API keys for **all three** AI capabilities — LLM, STT and
TTS. The provider names are still open (`Q-01`), so this ADR is about where
speech inference runs, not about which vendor runs it.

This is the last decision that can be taken cheaply. It determines the process
count, the latency budget, the privacy story, the cost model and the Uzbek
answer, and all five are written down across the pack. Deciding it after the
first voice slice (S11) would mean rewriting the diagrams and the consent screen
in week three.

## Options considered

### Option A — keep local STT and TTS, use the hosted keys for the LLM only

The pack as drafted. faster-whisper and Piper on the host, models loaded once in
the speech process, bounded concurrency because the memory says so.

Costs: 0.5-1.2 GB resident, a fifth process to run and supervise, CTranslate2
and ONNX native wheels on arm64 macOS, no Uzbek voice in the Piper catalog, and
a per-language accuracy ceiling fixed by what fits in the budget.

Buys: zero marginal cost per minute, no network leg inside the turn, and
candidate audio that never leaves the host.

### Option B — hosted STT and TTS behind the existing adapters, local VAD

Delete the speech process. `adapters/stt/` and `adapters/tts/` become streaming
network clients, called in-request by the API on the live path and by the worker
for re-transcription and the assistant's voice. `adapters/vad/silero.py` stays
and loads in the API's lifespan.

Costs: two more network legs inside the turn budget, per-minute and
per-character billing, provider jitter and rate limits in the hot path, and
candidate **audio** — not just the transcript — becoming third-party processing.

Buys: ~1.3-1.7 GB of budget back, one process fewer, vendor-grade accuracy
including languages the local budget could not reach, and streaming STT that
finalizes as the candidate stops speaking instead of transcribing an utterance
after the fact.

### Option C — hosted STT, local Piper TTS

A hybrid: the expensive, accuracy-critical half goes to the provider; synthesis
stays local because it is the cheaper model and the one the latency budget feels
first.

Costs: keeps a model-holding process alive for 80-150 MB, so the process count
and the supervision cost do not go away. Keeps the Uzbek TTS gap exactly where
it is.

## Decision

**Option B.** STT and TTS run on hosted APIs behind the existing adapter
interfaces. The dedicated speech process is removed from the design; the system
is **four processes** (API + WS, worker, migrations, frontend) plus Postgres,
Redis and MinIO.

**VAD stays local, and the reason is not inertia:**

1. **Barge-in.** `NFR-02` requires interviewer playback to stop within 300 ms of
   speech onset. A detector that lives at the far end of a provider connection
   cannot make that promise; one running in the API process can.
2. **It gates the hosted STT stream.** Holding an upstream transcription stream
   open for the whole session would bill silence, thinking pauses and the
   interviewer's own playback time. Local VAD opens the stream on speech onset
   and closes it after the silence window, so we pay for candidate speech only.

So the one local model is the smallest one in the stack (~2 MB), and it is there
for latency and cost, not for inference.

## Why not the others

**Option A** was the right answer to a question that no longer stands. Its best
argument is privacy: with local speech, no audio ever leaves the machine, and
that is a genuinely stronger position than any data-processing clause. It loses
because the quality ceiling it imposes is paid in the product's core claim.
This system grades people on **exact quoted evidence**, and a quote is only as
good as the transcript under it (`FAIR-08`, `FAIR-09`). A `base` int8 model
chosen because it fits 4.5 GB is a fairness ceiling, not an engineering
preference — and for Uzbek it is a wall: no `uz_UZ` Piper voice exists, so
Option A's honest outcome was "Uzbek is text-only". Keeping it also keeps a
fifth process, a 2.5 GB-of-wheels native toolchain on arm64, and a cold-start
cost, to avoid a per-minute bill the project is not paying for itself.

**Option C** halves the win without halving the cost. Its appeal is real —
synthesis is where the latency budget hurts most, and a local Piper voice has no
network leg at all. But the process that holds Piper is the same process the
design was trying to delete, so the supervision, the image size and the
"who owns the model" question all survive for 80-150 MB. And it keeps the Uzbek
TTS gap, which is the single clearest thing hosted TTS buys.

## Consequences

**Made easier**

- One fewer process, and the Redis-streams hop between API and speech is gone:
  two serialization boundaries leave the turn path, which partly offsets the
  network legs that arrive.
- **Streaming STT becomes the default** rather than a decision gated on the
  spike. Frames go upstream while the candidate is still talking, so the STT
  term shrinks to finalization latency instead of "transcribe the utterance
  after end-of-speech".
- ~1.3-1.7 GB of memory budget comes back. It is **recorded as headroom, not
  spent**: a larger embedder or reranker still has to be justified by a Recall@k
  number (`NFR-16`).
- The dependency risk drops: no CTranslate2, no Piper binary, no model files in
  MinIO. `onnxruntime`, `numpy` and `pypdf` remain the native wheels that matter
  ([../stack.md](../stack.md) §11).
- Uzbek becomes a **provider-capability question** — does the chosen STT support
  `uz`, does the TTS have a voice — instead of a memory question with a known
  bad answer (`FAIR-13`).

**Made harder, and accepted knowingly**

- **Candidate audio leaves the host.** This is the real price. Voice is personal
  data, and the consent screen must say that audio goes to a third-party
  processor before any capture happens (`FR-C-07`). `Q-08` stops being a
  formality: provider data terms (retention, training-on-data, residency) have
  to be read before a real person is recorded, and `Q-02` decides whether a real
  person ever is.
- **Three network legs in the turn budget** (STT finalize, LLM TTFT, TTS first
  chunk) where there was one. `NFR-01` is now a statement about the providers as
  much as about this code, and provider jitter is a user-visible failure mode.
- **Per-interview cost now has three terms**, not one: LLM tokens, STT minutes,
  TTS characters. `NFR-19`'s ceiling covers all three or it does not bound
  anything.
- **No offline path.** The voice interview cannot run without network. The test
  suite is unaffected, because `FR-H-04` is already satisfied by adapter fakes
  and recorded fixtures — but the demo now has a dependency the old design did
  not.
- **The concurrency cap changes its meaning.** It was bounded by model memory
  (1-2 on this host). It is now bounded by provider rate limits and the spend
  ceiling. The mechanism in [../diagrams/sequences.md](../diagrams/sequences.md)
  §2 is unchanged; only the number and its justification move (`NFR-05`,
  `A-04`).
- **STT drift becomes a fairness concern** of the kind `FAIR-15` already names
  for the LLM: the vendor can change the model behind the name. `stt_model` on
  `interview_turns` therefore stores `provider:model`, not a bare model name,
  so a WER measurement stays interpretable after a vendor-side change.

**Forced elsewhere in the pack**

C4 Level 1 gains STT and TTS as external systems and Level 2 loses the speech
container; `code-layout.md` drops `speech_server.py`; sequences §3 and §5 talk to
providers; `spike-voice-latency.md` becomes an end-to-end measurement instead of
a local-stages-only one. All of that is edited in the same commit as this ADR.

## Revisit when

- Provider data terms turn out to be unacceptable for candidate audio, or a
  client requires that audio never leave their infrastructure. Option A is still
  implementable behind the same two adapters — that is the point of the
  interface, and the cost of reversing is one adapter implementation plus a
  process, not a redesign.
- Measured provider latency puts p95 TTFA past `NFR-01` with the
  latency-hiding measures already applied. Then the local path returns for the
  leg that is slowest, most likely TTS.
- Per-interview speech cost exceeds the LLM cost by enough to matter at the
  volumes in `A-01`. Local TTS is the cheapest term to take back first.
