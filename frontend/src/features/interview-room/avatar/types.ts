export type AvatarActivity = "idle" | "speaking" | "listening" | "thinking";

export type AvatarGesture = "handup" | "index" | "ok" | "side" | "shrug";

/** What the interview room asks of whichever interviewer is on screen. */
export interface AvatarDriver {
  /** Connect the interviewer's audible speech here; the mouth follows it. */
  readonly speechInput: AudioNode;
  setActivity(activity: AvatarActivity): void;
  /** A new sentence began playing: eye contact and, maybe, a hand movement. */
  sentenceStarted(): void;
  /** Small acknowledging nod while the candidate speaks. */
  nod(): void;
  gesture(name: AvatarGesture): void;
  dispose(): void;
}
