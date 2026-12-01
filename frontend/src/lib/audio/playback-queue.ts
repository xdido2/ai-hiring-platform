/**
 * Plays the interviewer's speech: one binary frame per sentence, queued per
 * utterance and scheduled back to back on one AudioContext (stack.md: a Web
 * Audio queue with cancel, because barge-in must stop sound within 300 ms,
 * NFR-02).
 *
 * The server needs three facts from us (services/live.py):
 *  - `played_ms`: how much of this utterance the candidate actually heard,
 *    summed over sentences, so an interrupted question is stored as heard;
 *  - `ended`: only once `speech_end` has arrived AND every scheduled sentence
 *    has finished; a gap between sentences is not the end;
 *  - nothing for the ack clip ("Tushunarli."), which plays like a sentence.
 */
import { ACK_UTTERANCE } from "@/lib/ws/protocol";

interface Scheduled {
  source: AudioBufferSourceNode;
  start: number; // ctx time of the first sample
  duration: number; // seconds
}

interface Utterance {
  id: string;
  sentences: Scheduled[];
  speechEnded: boolean;
  startedReported: boolean;
  done: boolean;
}

export interface PlaybackEvents {
  /** A sentence's first sample is about to play: show its caption, gesture. */
  onSentence?: (utteranceId: string, index: number, text: string) => void;
  onStarted?: (utteranceId: string) => void;
  onProgress?: (utteranceId: string, playedMs: number) => void;
  /** All audio of the utterance was sent and has finished playing. */
  onDone?: (utteranceId: string, playedMs: number) => void;
  /** True while any sound is coming out. */
  onSpeaking?: (speaking: boolean) => void;
}

export function pcm16ToFloat(data: ArrayBuffer): Float32Array {
  const pcm = new Int16Array(data, 0, Math.floor(data.byteLength / 2));
  const out = new Float32Array(pcm.length);
  for (let i = 0; i < pcm.length; i++) out[i] = pcm[i]! / 0x8000;
  return out;
}

export class PlaybackQueue {
  private readonly ctx: AudioContext;
  private readonly output: AudioNode;
  private readonly events: PlaybackEvents;
  private readonly utterances = new Map<string, Utterance>();
  private readonly cancelled = new Set<string>();
  private nextFree = 0;
  private ticker = 0;
  private speaking = false;

  constructor(ctx: AudioContext, output: AudioNode, events: PlaybackEvents) {
    this.ctx = ctx;
    this.output = output;
    this.events = events;
    this.ticker = window.setInterval(() => this.tick(), 250);
  }

  isCancelled(id: string) {
    return this.cancelled.has(id);
  }

  /** Queue one sentence. Returns false if the utterance was already cancelled. */
  enqueue(utteranceId: string, index: number, samples: Float32Array, sampleRate: number, text: string): boolean {
    if (this.cancelled.has(utteranceId) || samples.length === 0) return false;
    const u = this.get(utteranceId);
    const buffer = this.ctx.createBuffer(1, samples.length, sampleRate);
    buffer.copyToChannel(samples as Float32Array<ArrayBuffer>, 0);
    const source = this.ctx.createBufferSource();
    source.buffer = buffer;
    source.connect(this.output);
    // The ack clip jumps the queue: it answers the candidate right now.
    const start = utteranceId === ACK_UTTERANCE ? this.ctx.currentTime + 0.02 : Math.max(this.ctx.currentTime + 0.03, this.nextFree);
    source.start(start);
    if (utteranceId !== ACK_UTTERANCE) this.nextFree = start + buffer.duration;
    u.sentences.push({ source, start, duration: buffer.duration });
    const lead = Math.max(0, (start - this.ctx.currentTime) * 1000);
    window.setTimeout(() => {
      if (!this.cancelled.has(utteranceId)) this.events.onSentence?.(utteranceId, index, text);
    }, lead);
    source.onended = () => this.tick();
    return true;
  }

  /** The server sent every sentence of this utterance (or synthesized none). */
  speechEnd(utteranceId: string) {
    if (this.cancelled.has(utteranceId)) return;
    const u = this.get(utteranceId);
    u.speechEnded = true;
    this.tick();
  }

  /** Barge-in or "still talking": silence it now and ignore its stragglers. */
  cancel(utteranceId: string): number {
    const u = this.utterances.get(utteranceId);
    const played = u ? this.playedMs(u) : 0;
    // The ack id is reused every turn: silence it, never blacklist it.
    if (utteranceId !== ACK_UTTERANCE) this.cancelled.add(utteranceId);
    if (u) {
      for (const s of u.sentences) {
        try {
          s.source.stop();
        } catch {
          /* not started yet */
        }
        s.source.disconnect();
      }
      this.utterances.delete(utteranceId);
    }
    this.nextFree = Math.min(this.nextFree, this.ctx.currentTime);
    this.tick();
    return played;
  }

  /** Stop everything (socket gone, room closed). */
  clear() {
    for (const id of [...this.utterances.keys()]) this.cancel(id);
  }

  /** Resolves when nothing is playing any more (or after maxMs). */
  drain(maxMs = 10_000): Promise<void> {
    return new Promise((resolve) => {
      const until = performance.now() + maxMs;
      const check = () => {
        if (!this.anyAudible() || performance.now() > until) resolve();
        else window.setTimeout(check, 150);
      };
      check();
    });
  }

  dispose() {
    window.clearInterval(this.ticker);
    this.clear();
  }

  private get(id: string): Utterance {
    let u = this.utterances.get(id);
    if (!u) {
      u = { id, sentences: [], speechEnded: false, startedReported: false, done: false };
      this.utterances.set(id, u);
    }
    return u;
  }

  private playedMs(u: Utterance) {
    const now = this.ctx.currentTime;
    let sum = 0;
    for (const s of u.sentences) sum += Math.max(0, Math.min(s.duration, now - s.start));
    return Math.round(sum * 1000);
  }

  private anyAudible() {
    const now = this.ctx.currentTime;
    for (const u of this.utterances.values()) {
      for (const s of u.sentences) if (now < s.start + s.duration) return true;
    }
    return false;
  }

  private tick() {
    const now = this.ctx.currentTime;
    for (const u of [...this.utterances.values()]) {
      if (u.done) continue;
      const played = this.playedMs(u);
      const isAck = u.id === ACK_UTTERANCE;
      if (!isAck && !u.startedReported && played > 0) {
        u.startedReported = true;
        this.events.onStarted?.(u.id);
      }
      const finished = u.sentences.every((s) => now >= s.start + s.duration);
      if (isAck) {
        if (finished && u.sentences.length > 0) this.utterances.delete(u.id);
        continue;
      }
      if (u.speechEnded && finished) {
        u.done = true;
        this.events.onDone?.(u.id, played);
        this.utterances.delete(u.id);
      } else if (played > 0) {
        this.events.onProgress?.(u.id, played);
      }
    }
    const audible = this.anyAudible();
    if (audible !== this.speaking) {
      this.speaking = audible;
      this.events.onSpeaking?.(audible);
    }
  }
}
