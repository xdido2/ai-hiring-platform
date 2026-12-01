/**
 * The one thing the scorecard, the transcript and the player share: a
 * playback position and a way to move it. Kept outside React state so the
 * 60 Hz `timeupdate` stream re-renders only what subscribes to it.
 */
import { createContext, useContext, useState, useSyncExternalStore, type ReactNode } from "react";

export interface Span {
  start: number;
  end: number | null;
}

interface Player {
  seek(ms: number, play: boolean): void;
}

export interface PlaybackStore {
  getMs(): number;
  setMs(ms: number): void;
  getSpan(): Span | null;
  getFocusTurn(): number | null;
  subscribe(cb: () => void): () => void;
  attach(player: Player | null): void;
  /** Jump to a moment; with audio, play from there. Without audio, focus the turn. */
  seek(ms: number, opts?: { end?: number | null; turnIndex?: number | null; play?: boolean }): void;
  hasAudio(): boolean;
}

function createStore(): PlaybackStore {
  let ms = 0;
  let span: Span | null = null;
  let focusTurn: number | null = null;
  let player: Player | null = null;
  const listeners = new Set<() => void>();
  const emit = () => listeners.forEach((l) => l());
  return {
    getMs: () => ms,
    setMs(next) {
      ms = next;
      if (span && span.end !== null && (next < span.start - 500 || next > span.end + 1500)) span = null;
      emit();
    },
    getSpan: () => span,
    getFocusTurn: () => focusTurn,
    subscribe(cb) {
      listeners.add(cb);
      return () => listeners.delete(cb);
    },
    attach(p) {
      player = p;
      emit();
    },
    seek(at, opts = {}) {
      span = { start: at, end: opts.end ?? null };
      focusTurn = opts.turnIndex ?? null;
      if (player) player.seek(at, opts.play ?? true);
      else ms = at;
      emit();
    },
    hasAudio: () => player !== null,
  };
}

const Ctx = createContext<PlaybackStore | null>(null);

export function PlaybackProvider({ children }: { children: ReactNode }) {
  const [store] = useState(createStore);
  return <Ctx.Provider value={store}>{children}</Ctx.Provider>;
}

export function usePlayback() {
  const store = useContext(Ctx);
  if (!store) throw new Error("usePlayback outside PlaybackProvider");
  return store;
}

export function usePlaybackMs() {
  const store = usePlayback();
  return useSyncExternalStore(store.subscribe, store.getMs);
}

export function usePlaybackSpan() {
  const store = usePlayback();
  return useSyncExternalStore(store.subscribe, store.getSpan);
}

export function useHasAudio() {
  const store = usePlayback();
  return useSyncExternalStore(store.subscribe, store.hasAudio);
}

export function useFocusTurn() {
  const store = usePlayback();
  return useSyncExternalStore(store.subscribe, store.getFocusTurn);
}
