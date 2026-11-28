# ADR-0012: Zehnmind gateway for every AI call; pause-chunked STT and sentence-level TTS

- **Date:** 2026-11-27
- **Status:** accepted

Amends [ADR-0011](0011-hosted-stt-and-tts-instead-of-local-inference.md). That
decision stands: speech is hosted and VAD stays local. Its assumption that the
provider would **stream** speech in both directions does not hold, and every
consequence built on that assumption is replaced here.

## Context

ADR-0011 was written before the vendor was known, and it assumed what most
speech APIs offer: frames go up while the candidate talks, and audio comes back
in chunks while the reply is still being synthesized. The pack wrote that down
as assumption `A-13` and said what would break if it were wrong.

On 2026-11-27 the key arrived and named the vendor. It is one gateway,
**Zehnmind** (`https://api.zehnmind.com/v1`, OpenAI-compatible, plus JSON-RPC 2.0
at `/rpc` and `/rpc/ws`). One project key, `ZEHN_API_KEY`, reaches all of it.
The provider's guide is [../../aiaas-guide.html](../../aiaas-guide.html).

| Capability | Model id | What the gateway offers |
| --- | --- | --- |
| LLM | `glm-5.3-flash` | Chat completions, SSE streaming, tools, `json_schema` output, `reasoning_effort` |
| STT | `zehn-whisper` | `uz`, `ru`, `en`, `kk`; segment and word timings with per-word probability; a `prompt` field for expected terms. **File upload only** |
| TTS | `omnivoice` | 22 built-in voices, all Uzbek speakers, default `sevara`; voice cloning. **Returns the whole file** |
| Embeddings, reranking | `zehn-embed`, `zehn-rerank` | See [ADR-0013](0013-hosted-embeddings-and-reranking.md) |

Three facts from the guide shape this decision:

1. **No streaming STT.** Audio goes up as a complete file (multipart over HTTP,
   or base64 over JSON-RPC). The guide's own advice for live speech is to cut
   chunks at pauses and send each one as it ends.
2. **No streaming TTS.** The answer is the whole audio file. The guide's advice
   is to split text at sentence ends.
3. **4 concurrent calls per service for the project.** The LLM, embeddings and
   reranking count as **one** service. Every key of the project shares these
   slots: the dev machine, the demo and any teammate all draw from the same 4.

The same day it was measured, with single calls, synthetic audio (the TTS output
fed back into the STT) and a home network. These numbers are a first look, not
the spike:

| Call | Input | Wall time |
| --- | --- | --- |
| STT | 2.9 s of audio | 0.58 s |
| STT | 17.9 s | 1.63 s |
| STT | 41.6 s | 3.32 s |
| STT | 83.2 s | 16.3 s |
| TTS | 55 characters (2.9 s of audio) | 0.51 s |
| TTS | 288 characters (17.9 s) | 1.15 s |
| TTS | 669 characters (41.6 s) | 2.87 s |
| LLM | streaming, time to first token | 0.21-0.23 s |
| LLM | short `json_schema` answer | 0.37 s |

STT time grows with the length of the audio, and past about a minute it grows
faster than the audio does. TTS time grows with the text, at roughly 1/16 of
real time plus ~0.3 s.

Uploading a 15-second answer whole after the candidate stops costs ~1.5 s of
STT alone. That leaves no room for the rest of `NFR-01`'s 1.5 s p50.

## Options considered

### Option A — utterance-level: one upload per answer, one synthesis per reply

Wait for the end-of-turn window, upload the whole answer, stream the LLM to
completion, synthesize the whole reply.

Costs: for a 15 s answer, the end-of-turn window (0.5-0.8 s) + STT (~1.5 s) + the
whole reply (~0.5 s) + TTS of ~250 characters (~1.0 s) ≈ **3.5-3.8 s** to first
audio, and it grows with how long the candidate talks. That penalizes exactly
the thorough answers the rubric rewards.

Buys: the simplest adapter, one STT call per turn, and transcripts with full
context and no chunk boundaries.

### Option B — pause-chunked STT and sentence-level TTS on this gateway

**STT.** Local VAD already tracks every pause. It closes a **chunk** at any
pause of ~250 ms once the chunk holds ≥ 2 s of speech, or at 25 s regardless.
Each chunk is uploaded as soon as it closes, while the candidate keeps talking.
The end-of-turn window (`NFR-03`, 300-800 ms) is longer than the chunk pause.
So when the turn ends, the last chunk (the **tail chunk**) has already been
transcribing for most of the window. Chunk timestamps are offset by the chunk
start and joined into one turn transcript.

**TTS.** The LLM stream is cut at sentence ends. The first complete sentence
goes to TTS at once, later sentences are synthesized while the first one plays,
and playback is a queue.

Estimated for the same 15 s answer: window 0.5-0.8 s + STT residual on the tail
0.2-0.4 s + LLM to the first sentence 0.3-0.5 s + TTS of that sentence 0.4-0.5 s
≈ **1.4-2.2 s**, and roughly flat in answer length.

Costs: more calls per turn (3-5 STT chunks + 1 LLM + 2-4 TTS); chunk boundaries
the STT model sees without context; a per-chunk billing round-up (each request
is billed to the next whole second); and turn assembly code in the adapter.

### Option C — a second vendor with real streaming for STT and TTS

Deepgram, ElevenLabs or similar for speech; Zehnmind for the LLM.

Costs: a paid account the project does not have. The team supplied Zehnmind
keys, not a budget. It also means two vendors' data terms instead of one
(`Q-08`), and a likely loss on Uzbek, where this gateway's 22 native voices are
the strongest offer measured so far.

### Option D — local streaming STT for the live leg only

faster-whisper in pseudo-streaming mode on the host.

Costs: everything [ADR-0011](0011-hosted-stt-and-tts-instead-of-local-inference.md)
rejected: a model-holding process, a `base`/`small` accuracy ceiling on the
evidence quotes, and no usable Uzbek.

## Decision

**Option B.** Every AI call goes to the Zehnmind gateway, behind the existing
per-capability adapters.

1. **STT is pause-chunked.** VAD closes chunks at pauses and caps them at 25 s;
   chunks upload while the candidate talks; the turn transcript is the ordered
   join. The chunk pause, the minimum chunk length and the end-of-turn window
   are three separate configuration values, and the spike sets them.
2. **The STT `prompt` carries a per-job vocabulary.** It holds terms taken from
   the job spec and the rubric, and the last sentence of the previous chunk so
   the boundary keeps context. It never carries recruiter notes or other
   candidates' data. Measured: with `prompt`, Uzbek and English spelled
   `PostgreSQL` and `FastAPI` correctly. Without it they came back as
   `pastkraskiy` and `postgres creole`.
3. **TTS is sentence-level.** One built-in voice per interview language,
   `sevara` by default. The adapter requests raw PCM and resamples at its own
   edge (`A-05`).
4. **Barge-in cancels three things:** the playback queue (locally, inside
   `NFR-02`), the TTS requests in flight, and the LLM stream. Cancelling the
   LLM stream stops the token spend as well as the audio.
5. **Provider slots are rationed in our code, not discovered by 429s.** There
   is one limiter per gateway pool (`stt`, `tts`, `llm`; embeddings and
   reranking draw from `llm`), held in Redis because the API and the worker are
   separate processes. Priority goes live turn first, then the recruiter
   assistant, then worker jobs. While any session is live, the worker may hold
   at most one `llm` slot.
6. **The session cap stays at 2.** Its justification changes. A live turn holds
   at most one LLM and one TTS slot, and briefly two STT slots while a chunk and
   the tail overlap. Two sessions plus the worker's one slot plus the assistant
   fit inside 4. A third session would not, at the moments that matter.
7. **The model that answered is stored, not the one that was asked for.** A
   request for `glm-5.3-flash` came back labelled `glm-5.2-private`. The
   response's `model` field goes into `llm_model`. STT does not echo a model,
   so `stt_model` stays `provider:configured-id`.
8. **The gateway's `available` flag is not a health check.** It read `false`
   for every LLM card while the LLM answered. Readiness is a cheap real call,
   made at startup and cached.
9. **Not used:** `zehn-face` (face recognition and liveness, which the key can
   reach but the guide does not document), diarization and speaker profiles,
   and voice cloning. Face data and voiceprints are biometric data with their
   own consent and fairness questions, and none of the three solves a problem
   this product has: speakers are labelled by the protocol, and built-in voices
   are enough for the interviewer.

## Why not the others

**Option A** has one real argument: it gives the STT model the whole answer,
and context improves transcription, which this product spends directly on
evidence quotes. That loses for two reasons. First, the latency it costs grows
with answer length, so thorough answers are penalized by the clock (`FAIR-10`'s
mechanism, applied to the whole answer instead of a pause). Second, most of the
lost context comes back two ways: the `prompt` carries the previous chunk's last
sentence, and the worker re-transcribes a low-confidence turn whole, as one
upload, before grading (`FAIR-08`). That happens off the live path, where length
costs nothing. Option A stays reachable as configuration: a chunk pause
longer than the end-of-turn window degenerates to it. The spike measures both.

**Option C** is what a funded team would do, and it is the strongest answer to
`NFR-01`. It loses on what the project has: one set of supplied keys, one data
processing relationship to clear (`Q-08`), and a provider whose Uzbek is better
than anything measured elsewhere. If the spike lands in the "> 2.5 s" row,
Option C is the first lever, before any local model.

**Option D** re-opens a decision taken the same morning for reasons that have
not changed. Streaming that only one leg needs does not justify bringing back
the model-holding process ADR-0011 removed.

## Consequences

**Made easier**

- **One vendor, one key, one set of data terms.** `NFR-10`'s three keys become
  one, and `Q-08` has one counterparty.
- **Word-level evidence is available.** Word timings come back on every chunk,
  so quotes link to the sentence, not the turn (`FR-G-03`). The per-word
  probability feeds `stt_confidence` and the repeat-request rule (`EC-S-02`).
- **Uzbek is the best-supported language, not the risk.** It has native voices
  and the only punctuated transcripts: Russian and English came back
  lower-case, without punctuation. `Q-05` was answered the same day: **Uzbek is
  the primary demo language**, with English and Russian offered as far as their
  measurement allows (`NFR-14`, ADR-0009).
- **Barge-in got cheaper to make correct.** There is no upstream stream to tear
  down: in-flight requests are cancelled and the next chunk is simply not sent.

**Made harder, and accepted knowingly**

- **`NFR-01` is at risk, and the spike decides it.** The estimate, 1.4-2.2 s,
  straddles the 1.5 s p50. Latency hiding stops being optional. The main tool
  is a short acknowledgement ("Tushunarli.") pre-synthesized per voice at
  session start, so it costs nothing at turn time. When one plays, the spike
  reports TTFA both to the acknowledgement and to the first content sentence,
  so a filler cannot hide a slow pipeline.
- **More calls per turn**, against a per-key requests-per-minute limit the
  guide does not state. Two live sessions at ~10 calls a turn come to roughly
  60 calls a minute. The limit goes to the provider as `Q-16`.
- **The per-chunk round-up** adds up to one billed second per chunk.
  `NFR-19`'s STT term is counted from the gateway's `usage.seconds`, not from
  audio length.
- **Transcripts need normalization before matching.** The STT writes Uzbek
  `ʻ` (U+02BB) as ASCII `'` and split `Oʻzingiz` into `O` and `'zingiz`. The LLM
  mixes both forms. Quote verification (`FR-E-06`) and the keyword half of
  hybrid search fold `ʻ ʼ ' ‘ ’` and backtick into one form first (`A-11`).
- **Russian writes English terms in Cyrillic** (`пайтон`, `постгрескуэл`), even
  with the `prompt`. Keyword search over Russian transcripts misses `Python`;
  the vector half of retrieval partly covers it. Recorded as a Russian-specific
  limitation for the recruiter assistant.
- **TTS for Russian and English uses Uzbek voices.** STT can read it back (WER
  21 % for Russian, 10 % for English on synthetic audio, mostly technical
  terms). Whether a listener hears an accent has not been checked yet, and it
  has to be before either language is demonstrated by voice.
- **One key reaches everything,** including face recognition and voice cloning.
  A leak exposes capabilities this product never uses. The provider can scope
  keys (a missing scope answers `403`), so a key without `face` and without
  voice creation is part of `Q-16`.

**Forced elsewhere in the pack**

`A-13` is falsified and recorded as such. The spike's stages 2 and 4 become "STT
tail" and "TTS first sentence". `stack.md` §6, `constraints.md`, the C4 model,
`sequences.md` §3, `code-layout.md` and `schema.dbml` (`tts_first_chunk_ms` →
`tts_first_sentence_ms`) follow. `EC-S-11`, about an upstream stream dropping,
becomes a failed chunk upload. All of that is in the same change as this ADR.

## Revisit when

- The spike lands p50 TTFA above 2.5 s with the acknowledgement and
  sentence-level TTS in place. Then Option C, for the slowest leg first.
- The gateway ships streaming STT or TTS. Then the chunker shrinks to a frame
  pump behind the same adapter, and ADR-0011's original consequence comes back.
- The requests-per-minute limit on the key turns out lower than the calls two
  sessions need. Then the chunk minimum rises, or the cap drops to 1.
