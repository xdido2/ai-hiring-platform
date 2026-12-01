import { describe, expect, it, vi, beforeEach, afterEach } from "vitest";
import { PlaybackQueue } from "./playback-queue";

class FakeSource {
  buffer: { duration: number } | null = null;
  onended: (() => void) | null = null;
  started = -1;
  stopped = false;
  connect() {}
  disconnect() {}
  start(at: number) {
    this.started = at;
  }
  stop() {
    this.stopped = true;
  }
}

class FakeContext {
  currentTime = 0;
  sources: FakeSource[] = [];
  createBuffer(_c: number, length: number, rate: number) {
    return { duration: length / rate, copyToChannel() {} };
  }
  createBufferSource() {
    const s = new FakeSource();
    this.sources.push(s);
    return s;
  }
}

const second = (rate = 16_000) => new Float32Array(rate);

describe("playback queue", () => {
  let ctx: FakeContext;
  beforeEach(() => {
    vi.useFakeTimers();
    ctx = new FakeContext();
  });
  afterEach(() => vi.useRealTimers());

  function make() {
    const events = { started: vi.fn(), progress: vi.fn(), done: vi.fn(), sentence: vi.fn() };
    const q = new PlaybackQueue(ctx as unknown as AudioContext, {} as AudioNode, {
      onStarted: events.started,
      onProgress: events.progress,
      onDone: events.done,
      onSentence: events.sentence,
    });
    return { q, events };
  }

  it("schedules sentences back to back and reports what was actually heard", () => {
    const { q, events } = make();
    q.enqueue("u1", 0, second(), 16_000, "Birinchi.");
    q.enqueue("u1", 1, second(), 16_000, "Ikkinchi.");
    expect(ctx.sources[1]!.started).toBeCloseTo(ctx.sources[0]!.started + 1, 5);
    ctx.currentTime = ctx.sources[0]!.started + 1.5;
    vi.advanceTimersByTime(260);
    expect(events.started).toHaveBeenCalledWith("u1");
    expect(events.progress).toHaveBeenLastCalledWith("u1", 1500);
    q.dispose();
  });

  it("says ended only after speech_end AND the last sentence finished", () => {
    const { q, events } = make();
    q.enqueue("u1", 0, second(), 16_000, "Savol.");
    ctx.currentTime = 2;
    vi.advanceTimersByTime(260);
    expect(events.done).not.toHaveBeenCalled(); // a gap between sentences is not the end
    q.speechEnd("u1");
    expect(events.done).toHaveBeenCalledWith("u1", 1000);
    q.dispose();
  });

  it("ends an utterance with no audio at once", () => {
    const { q, events } = make();
    q.speechEnd("empty");
    expect(events.done).toHaveBeenCalledWith("empty", 0);
    q.dispose();
  });

  it("cancel stops the sound and ignores stragglers for that utterance", () => {
    const { q, events } = make();
    q.enqueue("u1", 0, second(), 16_000, "Savol.");
    ctx.currentTime = ctx.sources[0]!.started + 0.4;
    expect(q.cancel("u1")).toBe(400);
    expect(ctx.sources[0]!.stopped).toBe(true);
    expect(q.enqueue("u1", 1, second(), 16_000, "Davomi.")).toBe(false);
    q.speechEnd("u1");
    expect(events.done).not.toHaveBeenCalled();
    q.dispose();
  });

  it("plays the ack clip without playback events and never blacklists it", () => {
    const { q, events } = make();
    q.enqueue("ack", 0, second(), 16_000, "");
    ctx.currentTime = 5;
    vi.advanceTimersByTime(260);
    q.cancel("ack");
    expect(q.enqueue("ack", 0, second(), 16_000, "")).toBe(true);
    expect(events.started).not.toHaveBeenCalled();
    expect(events.done).not.toHaveBeenCalled();
    q.dispose();
  });
});
