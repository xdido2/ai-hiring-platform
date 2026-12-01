/**
 * The staff session: a short-lived bearer token (30 min, no refresh endpoint)
 * kept in sessionStorage, so it survives a reload but not the tab. Expiry is
 * tracked locally to send the recruiter to login *before* a request fails.
 */
import { useSyncExternalStore } from "react";
import { readJSON, remove, writeJSON } from "./storage";

const KEY = "hiring.staff";

interface StaffSession {
  token: string;
  expiresAt: number;
}

let current: StaffSession | null = readJSON<StaffSession>("session", KEY);
const listeners = new Set<() => void>();

function emit() {
  listeners.forEach((l) => l());
}

export function getStaffToken(): string | null {
  if (!current) return null;
  if (Date.now() >= current.expiresAt) {
    clearStaffSession();
    return null;
  }
  return current.token;
}

export function setStaffSession(token: string, expiresInSec: number) {
  // A minute of margin: a request started at 29:59 must not race the expiry.
  current = { token, expiresAt: Date.now() + Math.max(60, expiresInSec - 60) * 1000 };
  writeJSON("session", KEY, current);
  emit();
}

export function clearStaffSession() {
  if (!current) return;
  current = null;
  remove("session", KEY);
  emit();
}

export function useStaffToken() {
  return useSyncExternalStore(
    (cb) => {
      listeners.add(cb);
      return () => listeners.delete(cb);
    },
    getStaffToken,
    () => null,
  );
}
