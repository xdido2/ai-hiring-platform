import type { Tone } from "@/components/ui/pill";
import type {
  ApplicationStage,
  CriterionVerdict,
  DocumentStatus,
  GradingStatus,
  JobStatus,
  SessionStatus,
  VerificationStatus,
} from "@/api/types";

export const jobStatusTone: Record<JobStatus, Tone> = { draft: "neutral", open: "olive", paused: "honey", closed: "outline" };

export const stageTone: Record<ApplicationStage, Tone> = {
  applied: "neutral",
  invited: "sky",
  screening_in_progress: "sky",
  pending_review: "honey",
  shortlisted: "olive",
  rejected: "clay",
};

export const docStatusTone: Record<DocumentStatus, Tone> = {
  uploaded: "neutral",
  parsing: "sky",
  parsed: "sky",
  indexing: "sky",
  indexed: "olive",
  failed: "clay",
};

export const sessionTone: Record<SessionStatus, Tone> = {
  pending: "neutral",
  active: "sky",
  disconnected: "honey",
  completed: "olive",
  abandoned: "clay",
  expired: "outline",
};

export const gradingTone: Record<GradingStatus, Tone> = {
  queued: "sky",
  running: "sky",
  awaiting_review: "honey",
  succeeded: "olive",
  failed: "clay",
};

/** not_assessed is neutral and dashed: an uncovered topic, never a failure (FAIR-04). */
export const verdictTone: Record<CriterionVerdict, Tone> = {
  met: "olive",
  partially_met: "honey",
  not_met: "clay",
  not_assessed: "outline",
};

export const verificationTone: Record<VerificationStatus, Tone> = {
  verified_exact: "olive",
  verified_fuzzy: "olive",
  unverified: "clay",
};
