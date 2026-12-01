/**
 * Browsers start audio only from a user gesture. The click on "Start
 * interview" creates the room's single AudioContext; the room reuses it for
 * the microphone, playback and the avatar's lip-sync.
 */
let ctx: AudioContext | null = null;

export function unlockAudio(): AudioContext {
  if (!ctx || ctx.state === "closed") ctx = new AudioContext({ latencyHint: "interactive" });
  void ctx.resume();
  return ctx;
}
