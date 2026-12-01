import { api } from "@/lib/api-client";
import type { ApplicationReceipt, CandidateStatus, InterviewLanguage, InterviewMode, InvitePreflight, JobPublic, SessionStart } from "./types";

// Candidate endpoints. The invite token always travels in a request body,
// never in a query string (security-boundaries.md §4).

export const publicJob = (jobId: string) => api.get<JobPublic>(`/candidate/jobs/${jobId}`, { audience: "none" });

export function applyToJob(input: { jobId: string; email: string; fullName: string; cv: File }) {
  const form = new FormData();
  form.set("job_id", input.jobId);
  form.set("email", input.email);
  form.set("full_name", input.fullName);
  form.set("cv", input.cv);
  return api.upload<ApplicationReceipt>("/candidate/applications", form, { audience: "none" });
}

export const resolveInvite = (token: string) =>
  api.post<InvitePreflight>("/candidate/invites/resolve", { token }, { audience: "none" });

/** `language` is the candidate's pick; left out, the job's language applies. */
export const startSession = (token: string, mode: InterviewMode, language?: InterviewLanguage) =>
  api.post<SessionStart>("/candidate/sessions", { token, consent: true, mode, language }, { audience: "none" });

export const candidateStatus = () => api.get<CandidateStatus>("/candidate/me/status", { audience: "candidate" });
