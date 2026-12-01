/**
 * What the candidate's tab remembers between reloads (sessionStorage only):
 * the invite token, to re-exchange it when the session credential expires
 * (close 4403), and the session credential itself, to rejoin without
 * spending another call from the shared 60/hour invite bucket.
 * Nothing here is ever put in a URL.
 */
import { readJSON, remove, writeJSON } from "./storage";
import type { InterviewLanguage, InterviewMode } from "@/api/types";

const KEY = "hiring.interview";

export interface CandidateSession {
  inviteToken: string;
  sessionToken?: string;
  sessionId?: string;
  expiresAt?: number;
  mode?: InterviewMode;
  language?: InterviewLanguage;
  displayName?: string;
}

export function loadCandidateSession(): CandidateSession | null {
  return readJSON<CandidateSession>("session", KEY);
}

export function saveCandidateSession(patch: Partial<CandidateSession> & { inviteToken?: string }) {
  const prev = loadCandidateSession();
  const inviteToken = patch.inviteToken ?? prev?.inviteToken;
  if (!inviteToken) return;
  writeJSON("session", KEY, { ...prev, ...patch, inviteToken });
}

export function candidateToken(): string | null {
  const s = loadCandidateSession();
  if (!s?.sessionToken || !s.expiresAt || Date.now() >= s.expiresAt) return null;
  return s.sessionToken;
}

export function clearCandidateSession() {
  remove("session", KEY);
}
