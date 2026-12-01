/**
 * Interview WebSocket protocol v1, mirrored from
 * backend/src/app/api/ws/protocol.py and services/live.py.
 *
 * Client -> server: JSON text frames, plus binary PCM16 LE mono microphone
 * audio at the rate declared in `start` (we always send 16 kHz, 20 ms frames).
 * Server -> client: JSON text frames; each `audio_start` is followed by ONE
 * binary frame holding a whole sentence of PCM16 LE mono at its sample_rate.
 */
import type { InterviewLanguage, InterviewMode, InterviewPhase } from "@/api/types";

export type UtteranceKind = "greet" | "cv_probe" | "question" | "followup" | "repeat" | "wrap_up" | "closing" | "nudge" | "rephrase";
export type EndReason = "completed" | "budget_exhausted" | "candidate_left" | "aborted_by_recruiter";

export type ClientMessage =
  | { type: "auth"; token: string }
  | { type: "start"; sample_rate: number }
  | { type: "text_answer"; text: string }
  | { type: "control"; action: "repeat" | "stop" | "switch_to_text" }
  | { type: "playback"; utterance_id: string; event: "started" | "progress" | "ended"; played_ms?: number }
  | { type: "ping" };

export interface ReadyTurn {
  turn_index: number;
  speaker: "interviewer" | "candidate";
  text: string | null;
}

export type ServerMessage =
  | {
      type: "ready";
      session_id: string;
      mode: InterviewMode;
      language: InterviewLanguage;
      phase: InterviewPhase;
      resumed: boolean;
      transcript: ReadyTurn[];
      remaining: { turns: number; seconds: number };
    }
  | { type: "utterance_start"; utterance_id: string; kind: UtteranceKind }
  | { type: "interviewer_text"; utterance_id: string; delta: string }
  | { type: "audio_start"; utterance_id: string; sentence_index: number; sample_rate: number; bytes: number; text: string }
  | { type: "audio_end"; utterance_id: string; sentence_index: number }
  | { type: "utterance_end"; utterance_id: string }
  | { type: "speech_end"; utterance_id: string; duration_ms: number }
  | { type: "listening" }
  | { type: "turn_committed"; turn_index: number; text: string }
  | { type: "playback_cancelled"; utterance_id: string }
  | { type: "notice"; code: "tts_degraded" | "mode_switched" | string; message: string }
  | { type: "ended"; reason: EndReason; message?: string }
  | { type: "error"; code: string; message: string }
  | { type: "pong" };

/** Close codes (protocol.py): what each means for the client. */
export const CLOSE = {
  normal: 1000,
  protocol: 4400, // too many bad audio frames: a client bug, but resumable
  unauthenticated: 4401, // no auth frame within 5 s
  refused: 4403, // credential invalid or expired: re-exchange the invite
  elsewhere: 4409, // another tab holds the session lock
  closed: 4410, // session over, or the rejoin window passed
} as const;

export const ACK_UTTERANCE = "ack";
export const SAMPLE_RATE = 16_000;
export const FRAME_SAMPLES = 320; // 20 ms at 16 kHz
