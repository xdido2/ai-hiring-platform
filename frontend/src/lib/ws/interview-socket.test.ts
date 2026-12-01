import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { InterviewSocket, type Final } from "./interview-socket";

class FakeWS {
  static OPEN = 1;
  static instances: FakeWS[] = [];
  readyState = 0;
  binaryType = "blob";
  sent: string[] = [];
  onopen: (() => void) | null = null;
  onmessage: ((ev: { data: unknown }) => void) | null = null;
  onclose: ((ev: { code: number; reason: string }) => void) | null = null;
  constructor(public url: string) {
    FakeWS.instances.push(this);
  }
  send(data: string) {
    this.sent.push(data);
  }
  close() {
    this.readyState = 3;
  }
  open() {
    this.readyState = 1;
    this.onopen?.();
  }
  ready() {
    this.onmessage?.({ data: JSON.stringify({ type: "ready", session_id: "s", mode: "voice", language: "uz", phase: "intro", resumed: false, transcript: [], remaining: { turns: 1, seconds: 1 } }) });
  }
  drop(code: number, reason = "") {
    this.readyState = 3;
    this.onclose?.({ code, reason });
  }
}

describe("InterviewSocket", () => {
  beforeEach(() => {
    vi.useFakeTimers();
    FakeWS.instances = [];
    vi.stubGlobal("WebSocket", FakeWS);
  });
  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });

  function make(renew = vi.fn(async () => "fresh")) {
    const finals: Final[] = [];
    const states: string[] = [];
    const s = new InterviewSocket({
      url: "ws://test/ws/interview",
      token: () => "tok",
      renewToken: renew,
      handlers: { onMessage: () => {}, onAudio: () => {}, onState: (x) => states.push(x), onFinal: (f) => finals.push(f) },
    });
    return { s, finals, states, renew };
  }

  it("authenticates with the first text frame, never the URL", () => {
    const { s } = make();
    s.connect();
    const ws = FakeWS.instances[0]!;
    expect(ws.url).toBe("ws://test/ws/interview");
    ws.open();
    expect(JSON.parse(ws.sent[0]!)).toEqual({ type: "auth", token: "tok" });
  });

  it("retries 4409 before ready (our own previous tab), gives up after ready", () => {
    const { s, finals } = make();
    s.connect();
    FakeWS.instances[0]!.drop(4409);
    vi.advanceTimersByTime(200);
    expect(FakeWS.instances).toHaveLength(2);
    const second = FakeWS.instances[1]!;
    second.open();
    second.ready();
    second.drop(4409);
    expect(finals).toEqual([{ kind: "elsewhere" }]);
  });

  it("reconnects after an abnormal drop and stops at 4410", () => {
    const { s, finals, states } = make();
    s.connect();
    FakeWS.instances[0]!.open();
    FakeWS.instances[0]!.ready();
    FakeWS.instances[0]!.drop(1006);
    expect(states).toContain("reconnecting");
    vi.advanceTimersByTime(500);
    expect(FakeWS.instances).toHaveLength(2);
    FakeWS.instances[1]!.drop(4410, "the time to rejoin has passed");
    expect(finals).toEqual([{ kind: "closed", reason: "the time to rejoin has passed" }]);
  });

  it("renews an expired credential once on 4403", async () => {
    const { s, renew } = make();
    s.connect();
    FakeWS.instances[0]!.drop(4403);
    await vi.waitFor(() => expect(FakeWS.instances).toHaveLength(2));
    expect(renew).toHaveBeenCalledTimes(1);
  });

  it("treats a normal close after ended as the end", () => {
    const { s, finals } = make();
    s.connect();
    const ws = FakeWS.instances[0]!;
    ws.open();
    ws.ready();
    ws.onmessage?.({ data: JSON.stringify({ type: "ended", reason: "completed" }) });
    ws.drop(1000);
    expect(finals).toEqual([{ kind: "ended" }]);
  });
});
