/**
 * After a redeploy an open tab still runs the old build. Its lazily loaded
 * route chunks are named by content hash, so the new build no longer has
 * them, and opening a tab fails with "Importing a module script failed"
 * (Safari) or "Failed to fetch dynamically imported module" (Chrome). The
 * cure is to load the new build: reload once. A short-lived marker stops a
 * reload loop when the server is really broken.
 */
const KEY = "hiring.reloaded-for-build";
const PATTERNS = [
  /Importing a module script failed/i,
  /Failed to fetch dynamically imported module/i,
  /error loading dynamically imported module/i,
  /Unable to preload CSS/i,
];

export function isStaleBuildError(error: unknown): boolean {
  const message = error instanceof Error ? error.message : String(error ?? "");
  return PATTERNS.some((p) => p.test(message));
}

/** Reloads at most once a minute; false when it already tried and the error is real. */
export function reloadForNewBuild(): boolean {
  try {
    const last = Number(sessionStorage.getItem(KEY) || 0);
    if (Date.now() - last < 60_000) return false;
    sessionStorage.setItem(KEY, String(Date.now()));
  } catch {
    // Storage blocked: reload anyway; the browser stops a tight loop itself.
  }
  window.location.reload();
  return true;
}
