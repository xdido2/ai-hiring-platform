import { describe, expect, it } from "vitest";
import { initialState, reduce, type RoomEvent, type RoomState } from "./state";

const run = (events: RoomEvent[], start: RoomState = initialState("voice")) => events.reduce(reduce, start);

const ready = (over: Partial<Extract<RoomEvent, { type: "ready" }>> = {}): RoomEvent => ({
  type: "ready",
  session_id: "s1",
  mode: "voice",
  language: "uz",
  phase: "intro",
  resumed: false,
  transcript: [],
  remaining: { turns: 8, seconds: 900 },
  ...over,
});

describe("interview room reducer", () => {
  it("rebuilds the conversation from ready.transcript after a rejoin", () => {
    const s = run([
      ready({
        resumed: true,
        transcript: [
          { turn_index: 0, speaker: "interviewer", text: "Salom!" },
          { turn_index: 1, speaker: "candidate", text: "Salom" },
        ],
      }),
    ]);
    expect(s.phase).toBe("live");
    expect(s.resumed).toBe(true);
    expect(s.turns.map((t) => [t.speaker, t.text])).toEqual([
      ["interviewer", "Salom!"],
      ["candidate", "Salom"],
    ]);
  });

  it("does not show the re-delivered question twice", () => {
    const s = run([
      ready({ transcript: [{ turn_index: 2, speaker: "interviewer", text: "Qaysi loyiha?" }] }),
      { type: "utterance_start", utterance_id: "abc-again", kind: "repeat" },
      { type: "interviewer_text", utterance_id: "abc-again", delta: "Qaysi loyiha?" },
      { type: "utterance_end", utterance_id: "abc-again" },
    ]);
    expect(s.turns.filter((t) => t.speaker === "interviewer")).toHaveLength(1);
  });

  it("upserts a merged answer by turn_index instead of appending", () => {
    const s = run([
      ready(),
      { type: "turn_committed", turn_index: 3, text: "Birinchi qism" },
      { type: "turn_committed", turn_index: 3, text: "Birinchi qism, davomi" },
    ]);
    const answers = s.turns.filter((t) => t.speaker === "candidate");
    expect(answers).toEqual([expect.objectContaining({ turnIndex: 3, text: "Birinchi qism, davomi" })]);
  });

  it("drops a reply cancelled before any of it played, marks one cut mid-way", () => {
    const base = run([
      ready(),
      { type: "utterance_start", utterance_id: "u1", kind: "question" },
      { type: "interviewer_text", utterance_id: "u1", delta: "Savol" },
    ]);
    const silent = reduce(base, { type: "local/cancelled", utteranceId: "u1", playedMs: 0 });
    expect(silent.turns.find((t) => t.utteranceId === "u1")).toBeUndefined();
    const heard = reduce(base, { type: "local/cancelled", utteranceId: "u1", playedMs: 900 });
    expect(heard.turns.find((t) => t.utteranceId === "u1")?.interrupted).toBe(true);
    expect(heard.activity).toBe("listening");
  });

  it("replaces the optimistic text answer when the server commits it", () => {
    const s = run(
      [ready({ mode: "text" }), { type: "local/answer-sent", text: "Javob" }, { type: "turn_committed", turn_index: 1, text: "Javob" }],
      initialState("text"),
    );
    const answers = s.turns.filter((t) => t.speaker === "candidate");
    expect(answers).toHaveLength(1);
    expect(answers[0]).toMatchObject({ text: "Javob", turnIndex: 1 });
    expect(answers[0]!.pending).toBeFalsy();
  });

  it("never says 'your turn' after the goodbye", () => {
    const s = run(
      [
        ready({ mode: "text" }),
        { type: "utterance_start", utterance_id: "bye", kind: "closing" },
        { type: "interviewer_text", utterance_id: "bye", delta: "Rahmat!" },
        { type: "utterance_end", utterance_id: "bye" },
      ],
      initialState("text"),
    );
    expect(s.activity).toBe("idle");
  });

  it("switches to text on mode_switched and keeps the end reason through the drain", () => {
    let s = run([ready(), { type: "notice", code: "mode_switched", message: "continuing in text" }]);
    expect(s.mode).toBe("text");
    s = reduce(s, { type: "ended", reason: "budget_exhausted" });
    expect(s.phase).toBe("ending");
    s = reduce(s, { type: "local/socket", state: "reconnecting" });
    expect(s.phase).toBe("ending");
    s = reduce(s, { type: "local/drained" });
    expect(s).toMatchObject({ phase: "ended", end: { reason: "budget_exhausted" } });
  });
});
