# Spike: voice turn latency

**Status:** not started. **Owner:** Abdurashid. **Budget:** half a day.
**Output:** one number with a breakdown, committed as CSV + findings.

Throwaway code, written before the rest of the design pack is finalized,
because several design decisions have no defensible answer without the measured
number. Lives in `spikes/voice_latency/` and is never imported by the
application.

## Question it answers

How long does one conversational turn take on this host, and where does the
time go?

**Turn latency (TTFA — time to first audio):** from the candidate's last speech
sample to the first interviewer audio sample reaching the speaker. This is what
a human perceives as "the pause before it answered", so it is the metric, not
total reply duration.

Also recorded: total reply duration, and cold-start cost (reported separately,
never inside a turn).

## Stages to instrument

Each stage gets its own timestamp. The point of the spike is the split, not the
total.

1. **End-of-speech detection** — from the last speech frame to the VAD
   declaring the turn over. Dominated by the silence window you choose
   (300-800 ms), so it is a tunable design parameter sitting inside the latency
   budget, not a fixed cost.
2. **STT** — audio in to final transcript out.
3. **LLM time-to-first-token** and time to the first complete sentence. The
   first sentence is what matters: TTS can start on it while the rest streams.
4. **TTS first chunk** — text in to first audio bytes out.
5. **Playback start** — buffer to speaker.

## What to build

A single Python process, no Docker, no database, no web layer: microphone in →
VAD → STT → LLM (streaming) → TTS → speaker out, with a timing row appended per
turn. Roughly 150 lines. Keep it crude; resist turning it into the app.

Audio format matters and is a common source of silent failure: 16 kHz, mono,
16-bit PCM throughout, with the VAD fed fixed-size frames of the size it
expects.

## Measurement protocol

- Warm up the models first, then run **10 turns** with spoken answers of
  5-15 seconds. Report p50 and p95 per stage, not an average of three tries.
- Run the same 10 answers through two STT model sizes. The larger model buys
  transcript accuracy, which this product spends directly on evidence quotes —
  a scorecard quoting a misheard sentence is worse than a slower interview. Note
  word error rate by eye on a few technical terms.
- Record the machine state (what else was running), because the budget is tight
  enough that it changes results.

## Thresholds and what each outcome decides

| TTFA (p50) | Reading | Design consequence |
| --- | --- | --- |
| < 1.2 s | Conversational | Utterance-level STT is enough. Simple design holds. |
| 1.2-2.5 s | Noticeable but usable | Keep utterance-level STT; hide latency (filler acknowledgement, start TTS on first sentence, pre-warm the LLM call on end-of-speech). |
| > 2.5 s | Breaks the illusion | Streaming/partial STT, or sending partial transcript to the LLM before end-of-speech, becomes necessary. Re-plan the interview loop. |

Decisions gated on this result: utterance-level vs streaming STT; whether the
LLM is called on partial transcript; whether barge-in is in scope for week 1 or
week 3; the silence-window value; STT model size.

## Known traps on this host

- Terminal needs macOS microphone permission; denial shows up as silent
  all-zero audio, not an error.
- Models must be loaded once, outside the measured loop.
- The browser will eventually send Opus, not raw PCM, so the production path
  adds a decode step this spike does not measure. Note it as a known gap rather
  than pretending the spike covers it.
- Thermal and memory pressure on 8 GB skew long runs; watch for swap.

## Definition of done

`spikes/voice_latency/results.csv` plus a findings section at the bottom of this
file: the measured table, the chosen silence window, the chosen STT model, and
which of the three outcome rows above the project landed in. That findings
section is the evidence behind the design decisions that follow — it belongs in
the repo, dated.
