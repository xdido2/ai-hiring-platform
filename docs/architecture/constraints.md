# Hardware & compute constraints

Everything in this design pack is shaped by one fact: the whole stack has to
run on a single dev machine with 8 GB of shared memory. Options from the brief
that cannot fit are ruled out here, once, with numbers, instead of being
quietly dropped later.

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
| Worker (grading, ingestion) | Docker | 250-400 MB + models |
| faster-whisper `base` int8 | worker/speech proc | 400-600 MB |
| faster-whisper `small` int8 | worker/speech proc | 800 MB-1 GB |
| Piper voice (medium) | speech proc | 80-150 MB |
| Embedding model (small, 384-768 dim) | worker | 150-500 MB |
| Reranker (MiniLM cross-encoder) | worker | 70-150 MB |
| Vite dev server + browser | host | 600 MB-1.5 GB |

The budget closes only if model-holding processes are few and shared. Loading
Whisper in both the API and the worker doubles the cost for no benefit, so
speech inference belongs in exactly one process that both reach over the
broker/socket.

## What this rules out, and why

**Local LLM (vLLM).** vLLM targets Linux + CUDA; on arm64 macOS there is no
supported path, and a useful 7B-class model in int4 would claim 4-5 GB on its
own — the entire remaining budget. **Decision: hosted LLM API behind a provider
interface.** The brief requires the test suite to pass without paid AI calls,
so the interface is not optional polish: it is what lets tests run against
recorded fixtures.

**BGE-M3 embeddings.** ~2.2 GB of weights and 1024-dim vectors. Out of budget.
A small English or multilingual model at 384-768 dim is the realistic pick; the
cost is retrieval quality, which the evaluation set is there to measure.

**Heavyweight reranking (bge-reranker-base, ~1.1 GB).** A MiniLM-class
cross-encoder fits; Recall@k with and without reranking gets reported either
way.

**Speaker diarization (PyAnnote).** Ruled out by design, not only by memory.
Speaker identity is already known from the protocol: candidate speech arrives
as inbound audio frames on the interview WebSocket, interviewer speech is
synthesized by us. Diarizing a stream whose speakers are structurally labelled
solves a problem the architecture does not have, and it would add ~1 GB plus
seconds of post-processing. Mixing the two into one file and then trying to
pull them apart would be the mistake; the session is stored as separate
labelled segments and mixed only for playback.

## Consequences to carry into the design

- Speech inference is a single process with a bounded concurrency limit, not a
  per-request import.
- Concurrent live interviews are bounded by a hard cap (likely 1-2 on this
  host). The cap belongs in config and in the capacity section of the design,
  with a documented rejection path when it is hit.
- Cold model load (seconds) is paid at process start, never inside a turn.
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

The design therefore targets a single host, with service addresses in config so
the topology remains a deployment parameter rather than a rewrite.

## Interview languages: EN + RU + UZ

Three languages are in scope, chosen deliberately. The consequences are uneven
and must be stated per language rather than promised uniformly, because this
product grades candidates on **exact quoted evidence** — a scorecard citing a
misheard sentence is worse than no scorecard.

**English** — first class. Whisper is strongest here, Piper has good voices.

**Russian** — well supported. Whisper handles it, Piper ships `ru_RU` voices,
multilingual embeddings cover it.

**Uzbek** — the risk, and it needs honest measurement rather than hope:

- Zero-shot Whisper on Uzbek is weak. A fine-tuning vendor reports ~28% CER for
  `large-v3` zero-shot on FLEURS + Common Voice
  ([BuzzASR/uzbek](https://huggingface.co/BuzzASR/uzbek)); a speech-API vendor
  claims 96.7% WER for `large-v3` on FLEURS Uzbek in a marketing comparison
  ([ElevenLabs](https://elevenlabs.io/speech-to-text/uzbek)). Treat both
  skeptically, but the direction is unambiguous.
- Uzbek-fine-tuned Whisper checkpoints report far better numbers — 12-26% WER
  depending on test set and normalization
  ([rubaistt_v2_medium](https://huggingface.co/islomov/rubaistt_v2_medium/blob/main/README.md)).
  They are `medium`/`large` class, which the memory budget cannot hold.
- Uzbek is agglutinative with wide dialect variation, which is why small models
  degrade hard ([FeruzaSpeech corpus](https://arxiv.org/html/2410.00035v1)).
- **TTS is the harder gap:** no `uz_UZ` voice is confirmed in the official Piper
  catalog ([rhasspy/piper-voices](https://huggingface.co/rhasspy/piper-voices)).
  Open Uzbek TTS exists outside Piper — Navoiy TTS on CosyVoice2-0.5B
  ([aisha-org/navoiy-tts](https://huggingface.co/aisha-org/navoiy-tts)), an
  F5-TTS Uzbek fine-tune ([mrmuminov/f5-tts-uzbek](https://huggingface.co/mrmuminov/f5-tts-uzbek))
  — but both are larger than Piper and need their own integration.

**Consequences for the design:**

1. Interview language is a **per-job configuration field**, not a global
   constant. The brief lists multi-language screening as a stretch goal; making
   it a parameter from the start costs nothing and is the only way three
   languages can be supported honestly.
2. The embedding model must be **multilingual from day one**. This is the one
   choice here that cannot be deferred: changing embedding models later means
   re-embedding the whole corpus. A small multilingual model at 384-768 dim fits
   the budget; an English-only model does not survive the requirement.
3. STT model size and language are per-language settings, and WER is **measured
   per language** on the evaluation set, with the result published in the report.
4. Uzbek TTS gets its own ADR. It may conclude that the Uzbek interview is text
   mode only, which is a defensible outcome if it is measured and stated.
5. Do not demo a spoken Uzbek interview unless the measurement supports it.
   Claiming three spoken languages and demonstrating one that mis-transcribes is
   the worst outcome available.
