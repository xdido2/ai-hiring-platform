# Hardware & compute constraints

Everything in this design pack is shaped by one fact: the whole stack has to
run on a single dev machine with 8 GB of shared memory. Options from the brief
that cannot fit are ruled out here, once, with numbers, instead of being
quietly dropped later.

**Amended 2026-11-27.** Hosted API keys were confirmed for LLM, STT **and** TTS,
so speech inference no longer runs here
([ADR-0011](decisions/0011-hosted-stt-and-tts-instead-of-local-inference.md)).
The vendor was named the same day: the **Zehnmind AI gateway**, which streams
neither STT nor TTS
([ADR-0012](decisions/0012-zehnmind-gateway-with-pause-chunked-stt-and-sentence-tts.md)).
It also serves BGE-M3 and a 4B reranker, so retrieval left the host too
([ADR-0013](decisions/0013-hosted-embeddings-and-reranking.md)). Together they
supersede the speech and retrieval rulings below. **The system now holds one
model, Silero VAD.** The rest of this document still holds; what changed is
marked in §"What hosted inference changed".

## Measured host

| Property | Value |
| --- | --- |
| CPU | Apple M1, 8 cores (4P + 4E), arm64 |
| Memory | 8 GB unified (CPU + GPU share it) |
| GPU | Apple integrated; Metal only, no CUDA |
| OS | macOS (Darwin 25.4) |
| Docker | 29.5.3, Compose v5.1.4 (Linux VM, memory carved out of the 8 GB) |
| FFmpeg | 8.1.2 (host) |
| Python | 3.9.6 system — project pins 3.12+ via `uv` |

Memory actually available to the stack: macOS idle takes ~2.5-3 GB, so the
working budget is **~4.5-5 GB** across Docker VM + host processes. Every number
below is an estimate to be replaced with measured RSS once the stack boots.

## Memory budget (estimates, to verify)

| Component | Where | Est. RSS |
| --- | --- | --- |
| PostgreSQL + pgvector | Docker | 300-500 MB |
| Redis | Docker | 30-60 MB |
| MinIO | Docker | 200-300 MB |
| Nginx | Docker | 10-20 MB |
| FastAPI (API + WS) | Docker | 250-400 MB |
| Silero VAD (ONNX, ~2 MB model) | inside the API | 40-80 MB |
| Worker (grading, ingestion) | Docker | 250-400 MB, no models |
| ~~Embedding model (small, 384-768 dim)~~ | ~~worker~~ | ~~150-500 MB~~ |
| ~~Reranker (MiniLM cross-encoder)~~ | ~~worker~~ | ~~70-150 MB~~ |
| Vite dev server + browser | host | 600 MB-1.5 GB |

~~faster-whisper `base`/`small` int8 (400 MB-1 GB)~~ and ~~Piper voice
(80-150 MB)~~ are struck out as of 2026-11-27: STT and TTS are hosted
([ADR-0011](decisions/0011-hosted-stt-and-tts-instead-of-local-inference.md)).
The embedder and reranker rows are struck out the same day: both are served by
the gateway ([ADR-0013](decisions/0013-hosted-embeddings-and-reranking.md)).
The rows stay visible because the measurement in `NFR-17` is published against
these estimates, and a reader comparing the two needs to see what left.

**One local model remains: Silero VAD, in the API.** The worker loads nothing;
it calls the gateway for embeddings, reranking, grading and the assistant's
voice. VAD lives in the API because barge-in cannot afford a hop and because it
decides where STT chunks close, not because of memory.

## What this rules out, and why

**Local LLM (vLLM).** vLLM targets Linux + CUDA; on arm64 macOS there is no
supported path, and a useful 7B-class model in int4 would claim 4-5 GB on its
own — the entire remaining budget. **Decision: hosted LLM API behind a provider
interface.** The brief requires the test suite to pass without paid AI calls,
so the interface is not optional polish: it is what lets tests run against
recorded fixtures.

**~~Local~~ BGE-M3 embeddings.** ~2.2 GB of weights and 1024-dim vectors, out of
budget on this host. **Superseded by
[ADR-0013](decisions/0013-hosted-embeddings-and-reranking.md):** BGE-M3 is the
embedder after all, served by the gateway as `zehn-embed`, so its weights never
load here. The 1024-dim vectors cost ~4 KB per chunk, which at 3-6 documents per
job (`A-03`) is noise.

**~~Local~~ heavyweight reranking (bge-reranker-base, ~1.1 GB).** Out of budget
here. **Superseded by ADR-0013:** the gateway's `zehn-rerank`
(Qwen3-Reranker-4B) does it, a model this host could never have held. Recall@k
with and without reranking is still reported (`NFR-16`).

The first draft said neither model would move without a Recall@k number, because
free memory is not a reason to load a bigger model. That argument was about
memory, and with nothing loaded locally it no longer applies. What replaced it
is the reason ADR-0013 gives: Uzbek became the primary language, and the small
local embedder was the weakest link for it.

**Speaker diarization (PyAnnote).** Ruled out by design, not only by memory.
Speaker identity is already known from the protocol: candidate speech arrives
as inbound audio frames on the interview WebSocket, interviewer speech is
synthesized by us. Diarizing a stream whose speakers are structurally labelled
solves a problem the architecture does not have, and it would add ~1 GB plus
seconds of post-processing. Mixing the two into one file and then trying to
pull them apart would be the mistake; the session is stored as separate
labelled segments and mixed only for playback.

## What hosted inference changed

Confirmed 2026-11-27, argued in
[ADR-0011](decisions/0011-hosted-stt-and-tts-instead-of-local-inference.md),
[ADR-0012](decisions/0012-zehnmind-gateway-with-pause-chunked-stt-and-sentence-tts.md)
and [ADR-0013](decisions/0013-hosted-embeddings-and-reranking.md). The short
version, because several other documents point here:

| Was | Is |
| --- | --- |
| STT and TTS run locally; only the LLM is external | Every AI capability is hosted on one vendor, the Zehnmind AI gateway, behind one project key. The system holds one model, Silero VAD |
| Five processes, one of them a dedicated speech process owning the models | Four processes. `adapters/stt/zehn.py` uploads pause-bounded chunks and `adapters/tts/zehn.py` synthesizes one sentence at a time. Neither streams, because the gateway does not |
| One network leg in the turn budget (LLM) | Three: the STT tail (the residual of the tail chunk's transcription), the LLM to its first sentence, and TTS of that sentence. The two Redis-streams hops left with the speech process |
| Candidate audio never leaves the host | Candidate **audio** is third-party processing, and the consent screen has to say so (`FR-C-07`, `Q-08`). Since ADR-0013, CV and document text are embedded at the same provider |
| Concurrency cap bounded by model memory (1-2) | The gateway allows **4 concurrent calls per service per project**, shared by every key. The LLM, embeddings and reranking count as one service. A Redis limiter rations the pools `stt`, `tts` and `llm`, live turns first. **The cap stays 2**, now justified by slots, not memory (`NFR-05`, `NFR-19`) |
| Uzbek voice mode limited by what fits in 4.5 GB | Uzbek is the gateway's best-supported language, and the primary demo language (`Q-05`, `FAIR-13`) |
| ~1.3-1.7 GB of the budget spent on speech models, plus 220-650 MB on retrieval models | That budget is free, and recorded as headroom rather than spent |

**VAD is the one piece that stays local**, for two reasons that are not about
memory. Barge-in must cancel playback within 300 ms without a round trip
(`NFR-02`). And VAD decides where STT chunks close: a short pause closes a chunk
so it can upload while the candidate keeps talking, and a longer one ends the
turn (`NFR-03`). There is no upstream stream to gate. But only speech the VAD
cut into a chunk is ever uploaded, so silence and the interviewer's own playback
are still never billed.

## Consequences to carry into the design

- The API holds exactly one model (Silero VAD, loaded in `lifespan`). The worker
  holds none. No other process loads anything.
- Concurrent live interviews are still bounded by a hard cap in config with a
  documented rejection path. The bound is the gateway's 4 slots per service and
  the spend ceiling, not resident memory. Two sessions, one worker slot and the
  recruiter assistant fit inside 4; a third session would not
  ([ADR-0012](decisions/0012-zehnmind-gateway-with-pause-chunked-stt-and-sentence-tts.md)).
- Cold model load (seconds) is paid at process start, never inside a turn. With
  only VAD left, it is close to nothing.
- Every AI call is now a network call, so **timeouts, retries and a degradation
  path are mandatory on every adapter**, not just the LLM one
  (`EC-S-01`…`EC-S-11`). The gateway's error body and status codes are uniform,
  so `adapters/gateway/client.py` maps them once.
- The frontend dev server runs on the host, outside Compose, during
  development; the Compose stack still has to boot the production path.

## Remote offload: `chaqa` — measured, and rejected

A second host was available and was measured on 2025-11-25 rather than assumed.

| Property | Value |
| --- | --- |
| OS | Ubuntu 26.04 LTS, x86_64 |
| CPU | 2 vCPU, Intel Xeon Skylake |
| Memory | 3.7 GB total, **2.0 GB available** |
| Swap | none |
| Disk | 20 GB free of 38 GB |
| GPU | none |
| Docker | 29.6.1 |
| Current load | ~15 running containers: two live application stacks, Postgres 17, Grafana, Prometheus, Mosquitto, several bots. Uptime 109 days. |
| Network | ICMP blocked; TCP handshake to :22 measured 106-382 ms from the dev machine, jittery |

**It is not offload capacity.** It has less free memory than the Mac can already
spare (2.0 GB against a 4.5-5 GB budget), two Skylake cores that are slower at
CPU inference than the M1's eight, no GPU, no swap to absorb a spike, and live
services whose uptime depends on it. Moving speech inference there would be
slower in absolute terms *and* add 100+ ms of jittery round-trip inside the turn
latency budget. Moving Postgres there would put that same jitter on every query
in the request path.

**The role it keeps:** an optional public deployment of the text-mode system for
the demo, and a place to run long batch jobs (corpus embedding, evaluation
sweeps) overnight. Nothing in the hot path, nothing the Compose stack requires.

**Re-read after 2026-11-27:** the rejection above was about *model inference*,
and with speech and retrieval hosted there is no inference left to offload. The
heavy work now happens at the gateway, reached from wherever the API runs. That makes
`chaqa` a more plausible **deployment** target than it was, since the stack it
would host is an API, a worker and three stores. It does not make it a better
one: 2.0 GB free, no swap and fifteen containers whose uptime matters is a thin
place to put a defense demo, and the jitter that used to sit inside the turn now
sits on every database query instead. Still optional, still not required by any
deliverable.

The design therefore targets a single host, with service addresses in config so
the topology remains a deployment parameter rather than a rewrite.

## Interview languages: UZ + RU + EN

Three languages are in scope, chosen deliberately. The consequences are uneven
and must be stated per language rather than promised uniformly, because this
product grades candidates on **exact quoted evidence**: a scorecard citing a
misheard sentence is worse than no scorecard.

**Inverted on 2026-11-27.** The first draft made English first class and Uzbek
the risk. Measured against the gateway the project actually has
([ADR-0012](decisions/0012-zehnmind-gateway-with-pause-chunked-stt-and-sentence-tts.md)),
the order is reversed, and `Q-05` was answered the same day: **Uzbek is the
primary demo language.** The numbers below are single calls on synthetic audio
(the gateway's own TTS fed back into its STT), so they are a ceiling, not an
estimate of real speech.

**Uzbek**: the best-supported language at this provider.

- All 22 built-in TTS voices are Uzbek speakers; `sevara` is the default.
- Its transcripts are the only ones that come back punctuated and capitalized.
- WER was 4.5-7.7 % on synthetic answers, and the errors were technical terms
  (`PostgreSQL` came back as `pastkraskiy`). With the per-job vocabulary in the
  STT `prompt`, those terms were spelled correctly.
- One trap: the STT writes the Uzbek letter `ʻ` (U+02BB) as ASCII `'` and split
  `Oʻzingiz` into two words. Quote verification and keyword search fold the
  apostrophe forms into one first (`domain/text/normalize.py`, `A-11`).

**Russian**: transcribed well, with two caveats.

- It is spoken by an Uzbek voice. STT reads it back (WER 21 % on synthetic
  audio, much of it normalization), but whether a listener hears an accent has
  not been checked.
- The transcript comes back lower-case without punctuation, and **English
  technical terms come back in Cyrillic** (`пайтон`, `постгрескуэл`), even with
  the `prompt` vocabulary. Keyword search over Russian transcripts misses
  `Python`; the vector half of retrieval partly covers it. A Russian-specific
  limitation for the recruiter assistant.

**English**: transcribed well, synthesized by an Uzbek voice.

- WER 10 % on synthetic audio, again mostly technical terms (`FastAPI` → `fast
  api`), which the `prompt` vocabulary fixed.
- Lower-case and unpunctuated, like Russian.
- Spoken by an Uzbek voice, with the accent unchecked.

**Background, kept from the first draft.** This is why Uzbek was the expected
risk, and why a vendor's language list is a marketing statement until it is
measured on this eval set:

- Zero-shot Whisper on Uzbek is weak. A fine-tuning vendor reports ~28% CER for
  `large-v3` zero-shot on FLEURS + Common Voice
  ([BuzzASR/uzbek](https://huggingface.co/BuzzASR/uzbek)); a speech-API vendor
  claims 96.7% WER for `large-v3` on FLEURS Uzbek in a marketing comparison
  ([ElevenLabs](https://elevenlabs.io/speech-to-text/uzbek)). Treat both
  skeptically, but the direction is unambiguous.
- Uzbek-fine-tuned Whisper checkpoints report far better numbers, 12-26% WER
  depending on test set and normalization
  ([rubaistt_v2_medium](https://huggingface.co/islomov/rubaistt_v2_medium/blob/main/README.md)).
  The gateway's `zehn-whisper` behaves like one of those, not like zero-shot
  `large-v3`, which is consistent with the synthetic numbers above.
- Uzbek is agglutinative with wide dialect variation, which is why small models
  degrade hard ([FeruzaSpeech corpus](https://arxiv.org/html/2410.00035v1)).
  Synthetic audio from one voice tests none of that, so real speakers will do
  worse than the numbers above.
- No `uz_UZ` voice is confirmed in the official Piper catalog
  ([rhasspy/piper-voices](https://huggingface.co/rhasspy/piper-voices)). That
  gap closed with hosting: the gateway's whole voice catalogue is Uzbek.

**Consequences for the design:**

1. Interview language is a **per-job configuration field**, not a global
   constant. The brief lists multi-language screening as a stretch goal; making
   it a parameter from the start costs nothing and is the only way three
   languages can be supported honestly.
2. The embedding model must be **multilingual from day one**, because changing
   it later means re-embedding the whole corpus. Since
   [ADR-0013](decisions/0013-hosted-embeddings-and-reranking.md) it is no longer
   local: BGE-M3 on the gateway, 1024 dim, which also matches a Russian query to
   an Uzbek transcript without translation.
3. The STT `language` is the session's configured language, and WER is
   **measured per language** on real speech in the evaluation set, with the
   result published in the report (`NFR-14`). The gateway has one STT model, so
   there is no tier to choose; the `prompt` vocabulary is the lever.
4. The language promise is settled in ADR-0009, as a provider-coverage
   question. Its framing is now "Uzbek by voice; English and Russian by voice
   only as far as their measurement and a listening check allow".
5. **Do not demo a spoken English or Russian interview until it has been
   listened to and measured.** An Uzbek voice reading English with an audible
   accent, or a Russian transcript full of Cyrillic `пайтон`, is a worse demo
   than an honest "text mode for this language".
