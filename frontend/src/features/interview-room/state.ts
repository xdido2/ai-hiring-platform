/**
 * Interview room state as a pure reducer over protocol messages plus a few
 * local events. No I/O here, so every ordering rule from services/live.py is
 * a unit test (state.test.ts):
 *  - ready.transcript rebuilds the conversation after a rejoin;
 *  - a "<id>-again" re-delivery of the last question is not shown twice;
 *  - turn_committed may repeat a turn_index with longer text (a paused
 *    answer merged, flags.continued): upsert, never append twice;
 *  - a reply cancelled before any of it played is removed (the candidate was
 *    still talking), one cancelled mid-sentence is marked interrupted.
 */
import type { InterviewLanguage, InterviewMode } from "@/api/types";
import type { ServerMessage, UtteranceKind } from "@/lib/ws/protocol";

export interface ChatTurn {
  key: string;
  speaker: "interviewer" | "candidate";
  text: string;
  turnIndex?: number;
  utteranceId?: string;
  streaming?: boolean;
  interrupted?: boolean;
  pending?: boolean;
}

export type Phase = "connecting" | "live" | "reconnecting" | "ending" | "ended" | "elsewhere" | "failed";
export type Activity = "idle" | "speaking" | "listening" | "thinking" | "waiting";

export interface EndInfo {
  reason: string;
  message?: string;
}

export interface RoomState {
  phase: Phase;
  mode: InterviewMode;
  language: InterviewLanguage | null;
  resumed: boolean;
  turns: ChatTurn[];
  utterance: { id: string; kind: UtteranceKind } | null;
  caption: string;
  activity: Activity;
  activitySince: number;
  notice: string | null;
  end: EndInfo | null;
}

export type LocalEvent =
  | { type: "local/caption"; text: string }
  | { type: "local/speaking"; speaking: boolean }
  | { type: "local/utterance-done"; utteranceId: string }
  | { type: "local/cancelled"; utteranceId: string; playedMs: number }
  | { type: "local/answer-sent"; text: string }
  | { type: "local/socket"; state: "connecting" | "open" | "reconnecting" | "closed" }
  | { type: "local/final"; phase: Phase; end?: EndInfo }
  | { type: "local/drained" }
  | { type: "local/notice"; code: string | null };

export type RoomEvent = ServerMessage | LocalEvent;

export function initialState(mode: InterviewMode): RoomState {
  return {
    phase: "connecting",
    mode,
    language: null,
    resumed: false,
    turns: [],
    utterance: null,
    caption: "",
    activity: "idle",
    activitySince: Date.now(),
    notice: null,
    end: null,
  };
}

function withActivity(state: RoomState, activity: Activity): RoomState {
  return state.activity === activity ? state : { ...state, activity, activitySince: Date.now() };
}

function lastInterviewerBefore(turns: ChatTurn[], key: string) {
  const idx = turns.findIndex((t) => t.key === key);
  for (let i = (idx < 0 ? turns.length : idx) - 1; i >= 0; i--) if (turns[i]!.speaker === "interviewer") return turns[i]!;
  return null;
}

export function reduce(state: RoomState, event: RoomEvent): RoomState {
  switch (event.type) {
    case "ready":
      return withActivity(
        {
          ...state,
          phase: "live",
          mode: event.mode,
          language: event.language,
          resumed: event.resumed,
          // Rebuild from the server: it is the record, the tab's memory is not.
          turns: event.transcript.map((t) => ({
            key: `t-${t.turn_index}`,
            speaker: t.speaker,
            text: t.text ?? "",
            turnIndex: t.turn_index,
          })),
          utterance: null,
          caption: "",
        },
        "idle",
      );

    case "utterance_start": {
      const turn: ChatTurn = { key: `u-${event.utterance_id}`, speaker: "interviewer", text: "", utteranceId: event.utterance_id, streaming: true };
      const next = { ...state, utterance: { id: event.utterance_id, kind: event.kind }, turns: [...state.turns.filter((t) => !t.pending || t.speaker !== "interviewer"), turn] };
      return withActivity(next, state.mode === "text" ? "speaking" : "thinking");
    }

    case "interviewer_text": {
      const key = `u-${event.utterance_id}`;
      return {
        ...state,
        turns: state.turns.map((t) => (t.key === key ? { ...t, text: t.text + event.delta } : t)),
        caption: state.mode === "text" || state.notice === "tts_degraded" ? state.caption + event.delta : state.caption,
      };
    }

    case "utterance_end": {
      const key = `u-${event.utterance_id}`;
      let turns = state.turns.map((t) => (t.key === key ? { ...t, streaming: false } : t));
      const turn = turns.find((t) => t.key === key);
      if (turn && event.utterance_id.endsWith("-again")) {
        const prev = lastInterviewerBefore(turns, key);
        if (prev && prev.text.trim() === turn.text.trim()) turns = turns.filter((t) => t.key !== key);
      }
      if (turn && !turn.text.trim()) turns = turns.filter((t) => t.key !== key);
      const next = { ...state, turns };
      // After the goodbye nobody waits for an answer: never say "your turn" then.
      const closing = state.utterance?.kind === "closing";
      return state.mode === "text" ? withActivity({ ...next, caption: "" }, closing ? "idle" : "waiting") : next;
    }

    case "listening":
      return withActivity(state, "listening");

    case "turn_committed": {
      const exists = state.turns.some((t) => t.turnIndex === event.turn_index && t.speaker === "candidate");
      const turns = exists
        ? state.turns.map((t) => (t.turnIndex === event.turn_index && t.speaker === "candidate" ? { ...t, text: event.text } : t))
        : [
            ...state.turns.filter((t) => !t.pending),
            { key: `t-${event.turn_index}`, speaker: "candidate" as const, text: event.text, turnIndex: event.turn_index },
          ];
      return withActivity({ ...state, turns }, "thinking");
    }

    case "notice":
      return { ...state, notice: event.code, mode: event.code === "mode_switched" ? "text" : state.mode };

    case "ended":
      return { ...state, phase: "ending", end: { reason: event.reason, message: event.message } };

    case "local/caption":
      return { ...state, caption: event.text };

    case "local/speaking":
      if (event.speaking) return withActivity(state, "speaking");
      return state.activity === "speaking" ? withActivity(state, "waiting") : state;

    case "local/utterance-done":
      if (state.utterance?.id !== event.utteranceId) return state;
      return withActivity({ ...state, caption: "" }, state.utterance.kind === "closing" ? "idle" : "waiting");

    case "local/cancelled": {
      const key = `u-${event.utteranceId}`;
      const turns =
        event.playedMs === 0
          ? state.turns.filter((t) => t.key !== key)
          : state.turns.map((t) => (t.key === key ? { ...t, interrupted: true, streaming: false } : t));
      return withActivity({ ...state, turns, caption: "" }, "listening");
    }

    case "local/answer-sent":
      return withActivity(
        { ...state, turns: [...state.turns, { key: `pending-${Date.now()}`, speaker: "candidate", text: event.text, pending: true }] },
        "thinking",
      );

    case "local/socket":
      if (state.phase === "ending" || state.phase === "ended") return state;
      if (event.state === "reconnecting") return { ...state, phase: "reconnecting" };
      if (event.state === "open") return { ...state, phase: "live" };
      return state;

    case "local/final":
      if (state.phase === "ending" || state.phase === "ended") return state;
      return { ...state, phase: event.phase, end: event.end ?? state.end };

    case "local/drained":
      return state.phase === "ending" ? { ...state, phase: "ended" } : state;

    case "local/notice":
      return { ...state, notice: event.code };

    default:
      return state;
  }
}
