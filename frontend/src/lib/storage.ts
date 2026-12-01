/**
 * Browser storage that never throws: private windows, blocked site data and
 * tests can all make the accessor fail, and the app must still render.
 */
type Area = "session" | "local";

function area(which: Area): Storage | null {
  try {
    return which === "session" ? window.sessionStorage : window.localStorage;
  } catch {
    return null;
  }
}

export function readJSON<T>(which: Area, key: string): T | null {
  try {
    const raw = area(which)?.getItem(key);
    return raw ? (JSON.parse(raw) as T) : null;
  } catch {
    return null;
  }
}

export function writeJSON(which: Area, key: string, value: unknown) {
  try {
    area(which)?.setItem(key, JSON.stringify(value));
  } catch {
    /* storage full or blocked: the value just won't survive a reload */
  }
}

export function remove(which: Area, key: string) {
  try {
    area(which)?.removeItem(key);
  } catch {
    /* ignore */
  }
}
