# Spike: voice turn latency

**Status:** not started; **unblocked on 2026-11-27 and first in line.**
**Owner:** Abdurashid. **Budget:** one day. It was half a day until 2026-11-28,
when the transport comparison and the two open design questions below were
added. **Output:** one number with a breakdown, committed as CSV + findings.

Throwaway code, written before the rest of the design pack is finalized,
because several design decisions have no defensible answer without the measured
number. Lives in `spikes/voice_latency/` and is never imported by the
application.

**What changed, twice.** The first version measured a local pipeline (Silero
VAD, faster-whisper, Piper) and said the LLM was "the one stage that needs a
key". [ADR-0011](decisions/0011-hosted-stt-and-tts-instead-of-local-inference.md)
moved STT and TTS to a provider, so the spike became a provider measurement
waiting on a vendor name. The vendor arrived the same day:
[ADR-0012](decisions/0012-zehnmind-gateway-with-pause-chunked-stt-and-sentence-tts.md)
names the **Zehnmind AI gateway** for every AI call. It also found that the
gateway streams neither STT nor TTS, so the pipeline this spike measures is
**pause-chunked STT and sentence-level TTS**, not three streams. Only the VAD
stage runs here; everything else is the gateway. The result is partly a
statement about a vendor and belongs in the report labelled as such.

## Question it answers

How long does one conversational turn take, where does the time go, and how much
of it is ours. Second question, new with ADR-0012: does pause-chunking actually
take STT off the critical path, or does the STT term still grow with how long
the candidate talks.

**Turn latency (TTFA — time to first audio):** from the candidate's last speech
sample to the first interviewer audio sample reaching the speaker. This is what
a human perceives as "the pause before it answered", so it is the metric, not
total reply duration.

When an **acknowledgement clip** ("Tushunarli.", pre-synthesized per voice at
session start) plays, TTFA is reported twice: to the acknowledgement and to the
first content sentence. A filler must not be able to hide a slow pipeline.

Also recorded: total reply duration, the network baseline to the gateway, and
connection warm-up cost (reported separately, never inside a turn).

## Stages to instrument

Each stage gets its own timestamp. The point of the spike is the split, not the
total, and *which side of the network* each stage sits on.

| # | Stage | Whose | Note |
| --- | --- | --- | --- |
| 1 | End-of-turn detection | **ours** | Last speech frame to the local VAD declaring the turn over. Dominated by the end-of-turn window (300-800 ms, `NFR-03`), so it is a tunable design parameter inside the budget, not a fixed cost |
| 2 | STT tail | provider | The residual of the **tail chunk**'s transcription after the end-of-turn window closes. Earlier chunks were uploaded while the candidate was still talking, and the tail has been transcribing since the chunk pause. **If this stage scales with answer length, chunking is not working** — that is the finding to look for |
| 3 | LLM to first sentence | provider | Time to the first complete sentence of the stream, not to the first token: sentence-level TTS cannot start on a fragment. Under a structured output contract (open question 1 below), the first sentence of the spoken field |
| 4 | TTS first sentence | provider | That sentence in, its whole audio file out. The gateway returns complete files, so this grows with sentence length |
| 5 | Playback start | ours | Buffer to speaker |

Measured separately, outside the turn loop, so provider latency can be told
apart from provider *processing*:

- **Network baseline** — plain round-trip to `api.zehnmind.com`, 20 samples.
- **Connection warm-up** — TLS handshake and HTTP keep-alive on the shared
  client, or opening the JSON-RPC WebSocket (0.10-0.12 s, measured
  2026-11-28). Paid at session start in the real system, never inside a turn,
  which is an implementation requirement this number justifies.

## What to build

A single Python process, no Docker, no database, no web layer: microphone in →
local VAD → **pause-chunked uploads while the candidate speaks** → LLM over SSE
→ **sentence-level TTS** → playback queue → speaker, with a timing row appended
per turn. Roughly 200 lines. Keep it crude; resist turning it into the app.

The tuned parameters, each a separate setting:

- **Chunk pause** — the short pause (~250 ms to start) that closes a chunk.
- **Minimum chunk length** — a chunk closes on a pause only once it holds ≥ 2 s
  of speech (hard cap 25 s, from the provider's guide).
- **End-of-turn window** — the longer pause that ends the turn (`NFR-03`).
- **TTS `num_step`** — synthesis steps. The spike starts at **16**, not the
  gateway's default 32: the sweep below found no measurable or audible
  difference and roughly half the synthesis time.
- **STT `beam_size`** — search width of the decoder. It is exposed by
  `stt.transcribe` over JSON-RPC and is absent from the HTTP guide; whether the
  HTTP route accepts the same field is part of the check. Sweep it the way
  `num_step` was swept: latency against word errors on technical terms. Its
  default is not documented, so record what the gateway uses when it is
  omitted.
- **STT `vad_filter`** — the gateway's own silence filter, also RPC-only in the
  guide. Run with it **off** unless the spike shows a reason otherwise: our VAD
  already cut the chunk, and a second filter can drop quiet speech, which would
  penalize soft-spoken candidates rather than slow ones (`FAIR-10`). Record its
  default, and check that word timestamps stay aligned to the chunk when it is
  on.

The chunk pause has to be shorter than the end-of-turn window, or the tail chunk
cannot start transcribing before the turn ends and Option B degenerates into
Option A.

Two things that are easy to get wrong and silently ruin the number:

- **Audio format.** 16 kHz, mono, 16-bit PCM throughout, with the VAD fed
  fixed-size frames of the size it expects. The TTS returns 24 kHz; resampling
  is a conversion at the edge of the adapter, not a change to the internal format
  (`A-05`).
- **Chunk timestamps.** Every chunk's word timings start at zero. Offset each by
  its chunk's start before joining, or the word-level evidence links
  (`FR-G-03`) point at the wrong second.

## Measurement protocol

- Warm the connection first, then run **10 turns** with spoken answers of
  5-15 seconds. Report p50 and p95 per stage, not an average of three tries.
- Run the same 10 answers through **both options from ADR-0012**: Option A
  (utterance-level: upload the whole answer after the end-of-turn window,
  synthesize the whole reply) and Option B (pause-chunked STT, sentence-level
  TTS). The gateway has one STT model, so there is no tier to compare; the two
  pipelines are the comparison. A chunk pause longer than the end-of-turn window
  turns B into A, so both run through the same code.
- Run the STT **with and without the `prompt` vocabulary** (terms from a job
  spec and rubric). Note word error rate by eye on a few technical terms; the
  real WER pass is a separate eval job (`NFR-14`).
- Record the network conditions and the machine state. A number measured on home
  wifi is not the number the demo will have, and saying so is cheaper than being
  asked.
- **Transport: one JSON-RPC WebSocket session against HTTP, for all three
  services.** The WebSocket (`wss://api.zehnmind.com/rpc/ws`) does not stream
  STT or TTS. That was checked on 2026-11-28 (table below): only the LLM
  streams. What it can still buy is one open connection per interview, several
  requests in flight on one socket, and `rpc.cancel` for *any* in-flight request
  of the session, including a TTS synthesis, not only the LLM stream. Run the
  same 10 turns both ways and measure:
  - per-call overhead on a warm connection, HTTP keep-alive against the socket;
  - **cancel latency on barge-in**: from the cancel to the last `llm.chunk`
    received, and whether a cancelled `tts.synthesize` still answers;
  - **head-of-line blocking**: a chunk upload is base64 (a third larger) and
    occupies the socket while it is sent, so time a TTS answer and LLM chunks
    that arrive during an upload;
  - reconnect: what a dropped socket costs mid-turn (`EC-S-11`).

  Adopt the WebSocket for all three services only if cancellation is
  measurably better and head-of-line blocking stays out of the turn budget.
  Otherwise keep HTTP for STT and TTS, and pick either for the LLM.
- **Sweep `beam_size`** on the same 10 answers: omitted (the default), 1, and
  one value above the default. Report STT tail latency and errors on technical
  terms for each.

## Preliminary single-call numbers (2026-11-27, not the spike)

Measured while reading the provider's guide: single calls, synthetic audio (the
gateway's own TTS output fed back into its STT), home network. They size the
problem; they do not replace the 10-turn measurement.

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

The estimate these give for a 15 s answer:

| Stage | Option A (utterance-level) | Option B (pause-chunked + sentence TTS) |
| --- | --- | --- |
| End-of-turn window | 0.5-0.8 s | 0.5-0.8 s |
| STT | ~1.5 s (the whole answer) | 0.2-0.4 s (residual on the tail chunk) |
| LLM | ~0.5 s (the whole reply) | 0.3-0.5 s (to the first sentence) |
| TTS | ~1.0 s (~250 characters) | 0.4-0.5 s (the first sentence) |
| **TTFA** | **~3.5-3.8 s**, growing with answer length | **~1.4-2.2 s**, roughly flat |

Option B straddles `NFR-01`'s 1.5 s p50, which is why the acknowledgement clip
is designed in rather than held in reserve.

**TTS `num_step` sweep.** Same 135-character Uzbek sentence (8.6 s of audio),
voice `sevara`. Latency is the median of 3 runs. Quality was checked by feeding
each result back into the STT, and by ear for 8, 16 and 32.

| `num_step` | Synthesis, median | STT on the result |
| --- | --- | --- |
| 1 | 67 ms | unintelligible: one word recognized |
| 2 | 99 ms | 61 % word errors |
| 4 | 123 ms | 22 % word errors |
| 8 | 173 ms | no errors; worst-word confidence drops to 0.74 |
| 16 | 302 ms | no errors; confidence equal to the default |
| 32 (default) | 539 ms | reference |
| 64 | 1010 ms | no errors; no gain over 32 |

Synthesis time is linear in the step count. Audio length is not affected: the
model sets duration separately, so every variant lasts 8.6 s. Two runs with
identical settings also differ slightly, because the model samples. No
difference between 16 and 32 was heard in a listening comparison on
2026-11-27, so 16 saves ~240 ms per sentence at no measured cost. The first
sentence of a reply is shorter than this one, so its synthesis is shorter too.

**What the JSON-RPC WebSocket streams (2026-11-28).** One session; each
request's frames were counted until its final answer arrived. The guide
presents the socket "for realtime work"; this checks what that means.

| Method | Frames before the answer | Answer |
| --- | --- | --- |
| `tts.synthesize`, `num_step` 16 | **0** | after 0.29 s, the whole audio (206 KB) in one message |
| `stt.transcribe`, 10.8 s clip | **0** | after 1.15-1.21 s, the whole transcript; the same call over HTTP on a new connection took 1.18 s |
| `stt.transcribe`, `beam_size` 1 | **0** | after 1.03-1.07 s, identical text. A single run, inside the noise; this is why the sweep above exists |
| `llm.stream_chat_completion` | **46-56** `llm.chunk` notifications | first chunk after 0.23-0.54 s |

The `rpc.discover` schema says the same: `stt.transcribe` takes the whole audio
as one base64 parameter, `tts.synthesize` returns one object with the whole
audio, and only the two `llm.stream_*` methods declare notifications. So
ADR-0012's premise stands on both transports. The socket is a connection and
cancellation question, not a streaming one.

## Open design questions the spike settles

Two questions surfaced after ADR-0012 was accepted. Neither has an answer that
can be argued without the number, so each gets a measurement here.

### 1. Structured output against sentence-level TTS

**Found on 2026-11-27.** Asked for one follow-up question of at most two
sentences, the model answered in Russian with commentary around it: «Кандидат
упомянул «транзакции» слишком обще — задам уточняющий вопрос: «…»». With
sentence-level TTS, that commentary would be spoken to the candidate. A
structured output contract (`json_schema`) prevents it, and grading already
uses one. But a JSON document is not a stream of sentences, and sentence-level
TTS needs sentences as they arrive.

| Option | How | Cost |
| --- | --- | --- |
| A. Plain text, guarded | Stream free text; a stricter prompt, plus a check on the first sentence that rejects meta-commentary before it reaches TTS | The fastest path, and the weakest guarantee: the check is a pattern list, and a leak it misses is spoken |
| B. JSON, spoken field streamed | `json_schema` with the spoken `question` property **first**; read its string value out of the stream as characters arrive, and cut sentences from that | A small incremental extractor for one JSON string, including escapes. It depends on the gateway emitting properties in schema order, which has to be checked |
| C. Tool call, arguments streamed | The question as the argument of a tool call, with sentences cut from the streamed argument deltas | Works only if the gateway streams tool-call argument deltas rather than sending them whole at the end; unverified |

Measure over the 10 turns, in all three languages: TTFA for A against B, and
how often meta-commentary leaks under A. For B, check the property order. For C,
check whether argument deltas stream at all. The outcome decides the output
contract of the interview graph's question node. Leaning B, if it costs under
~100 ms: one contract for the question node and the grader, and the leak
impossible rather than unlikely.

### 2. The short tail

A chunk closes on a chunk pause only once it holds the minimum length (2 s).
When the candidate's last stretch of speech is shorter than that, the chunk
pause does not close it. The tail is uploaded only when the end-of-turn window
closes, and it loses the head start that Option B depends on (~0.45 s at the
starting settings).

| Option | How | Cost |
| --- | --- | --- |
| A. Accept it | A short tail is short audio, so its transcription is short too (~0.5 s for 2-3 s of speech) | That ~0.5 s lands on the critical path of exactly the turns that end with a short sentence |
| B. Speculative tail | At every chunk pause, upload whatever is buffered even below the minimum. If speech resumes, discard that result and keep buffering | One billed second per discarded speculation (per-chunk round-up), one more `stt` slot in flight, and short-audio uploads |
| C. Re-send with context | On end of turn, upload the previous chunk and the short tail together | More audio per turn and a duplicate billed span, in exchange for context at the boundary |

Measure: how often the tail is under 2 s across the 10 answers; STT tail latency
under A and B; billed seconds against audio seconds for each. Leaning A unless
short tails are common: it is the only option with no cost when they are rare.

## Thresholds and what each outcome decides

| TTFA (p50) | Reading | Design consequence |
| --- | --- | --- |
| < 1.2 s | Conversational | Design holds as drawn. Ship it. |
| 1.2-2.5 s | Noticeable but usable | Latency hiding is mandatory, and ADR-0012 already assumes this row: acknowledgement clip, TTS on the first sentence, LLM call started the moment the tail transcript lands. The end-of-turn window is the one stage still ours to shorten. |
| > 2.5 s | Breaks the illusion | Find which side it is on. Ours (stages 1, 5) is our bug. Provider (2-4) is a vendor decision: ADR-0012's Option C (a streaming speech vendor for the slowest leg) first, and a local leg last, which ADR-0011 left implementable behind the same adapter. |

Decisions gated on this result: the end-of-turn window default (`NFR-03`); the
chunk pause and minimum chunk length; whether the STT `prompt` vocabulary earns
its place; the STT `beam_size` and `vad_filter` settings; the transport, HTTP
or one JSON-RPC WebSocket session; the output contract of the question node
(open question 1); the short-tail policy (open question 2); whether barge-in is
in scope for the first voice slice or the last; and whether the session cap of
2 holds against the measured calls per turn.

## Known traps

- Terminal needs macOS microphone permission; denial shows up as silent
  all-zero audio, not an error.
- The connection must be warmed once, outside the measured loop. Otherwise the
  first turn carries a TLS handshake and the p50 is fiction.
- **Chunk boundaries.** The STT sees each chunk without the one before it. A
  chunk cut mid-word, or a tail too short to carry context, shows up as WER, not
  latency. Cut only on VAD pauses, and pass the previous chunk's last sentence in
  the `prompt`.
- **Per-chunk billing round-up.** The gateway bills each STT request to the next
  whole second (`usage.seconds`). More, shorter chunks cost more. Record billed
  seconds against audio seconds per turn, since `NFR-19` is counted from the
  former.
- **Rate limits look like latency.** The gateway allows **4 concurrent calls per
  service**, and every key of the project shares them: the dev machine, the demo
  and any teammate draw from the same slots. The LLM, embeddings and reranking
  count as one service. Run the spike with nothing else using the key, and check
  for `429` and `Retry-After` before believing a slow outlier. The
  requests-per-minute limit is not in the guide (`Q-16`).
- **The two transports spell things differently.** Over JSON-RPC, TTS formats
  are enum names (`AUDIO_FORMAT_WAV`, `AUDIO_FORMAT_PCM`). Sending `wav` answers
  `-32602 Invalid params`, while HTTP takes `wav`. Audio travels as base64 over
  RPC, so every upload grows by a third.
- The browser will eventually send Opus, not raw PCM, so the production path
  adds a decode step this spike does not measure. Note it as a known gap rather
  than pretending the spike covers it.
- Keys in a throwaway script are still keys: read `ZEHN_API_KEY` from the
  environment, never print it, and keep `spikes/` out of any commit that could
  carry a `.env` (`NFR-10`).

The old trap about the provider's own endpointing has changed shape. The gateway
does not decide when a turn ends, because a file upload has no end-of-speech
detection, so the end of the turn is ours to tune and `A-15` no longer applies.
What it does have is `vad_filter`, a silence filter applied inside the file.
That one cannot cut a turn short, but it can drop quiet speech, which is why the
spike runs with it off (see the tuned parameters).

## Definition of done

`spikes/voice_latency/results.csv` plus a findings section at the bottom of this
file: the measured table per stage **and per side of the network**, for both
Option A and Option B; the network baseline; the chosen end-of-turn window,
chunk pause and minimum chunk length; the chosen `num_step`, `beam_size` and
`vad_filter`; the transport chosen and the cancel and head-of-line numbers
behind it; the answers to the two open design questions; billed against audio
STT seconds; the
gateway model ids used (`glm-5.3-flash` and the `model` it actually answered
with, `zehn-whisper`, `omnivoice`); and which of the three outcome rows above
the project landed in. That findings section is the evidence behind the design
decisions that follow — it belongs in the repo, dated.
