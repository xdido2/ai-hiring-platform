import { keepPreviousData, useInfiniteQuery, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api-client";
import { qk } from "./keys";
import type {
  Application,
  ApplicationStage,
  AuditEntry,
  Conversation,
  DecisionInput,
  DecisionOut,
  DecisionRecord,
  DocumentKind,
  DocumentOut,
  Invite,
  InviteIssued,
  Job,
  JobInput,
  JobStatus,
  Me,
  Message,
  OverrideCreated,
  PipelinePage,
  Recording,
  Rubric,
  RubricInput,
  Scorecard,
  SearchHit,
  Session,
  StageCounts,
  TokenOut,
  TrustLevel,
  Turn,
  UploadOut,
  CriterionVerdict,
} from "./types";

const V1 = "/api/v1";

// ------------------------------------------------------------------ auth

export const login = (email: string, password: string) =>
  api.post<TokenOut>(`${V1}/auth/login`, { email, password }, { audience: "none" });

export function useMe(enabled = true) {
  return useQuery({ queryKey: qk.me, queryFn: () => api.get<Me>(`${V1}/auth/me`), enabled, staleTime: 5 * 60_000 });
}

// ------------------------------------------------------------------ jobs & rubrics

/** A short fixed sentence in this voice and language (WAV), cached by the API per pair. */
export const fetchVoicePreview = (voiceId: string, language: string) =>
  api.blob(`${V1}/voices/${encodeURIComponent(voiceId)}/preview`, { query: { language } });

export function useJobs(status?: JobStatus) {
  return useQuery({
    queryKey: qk.jobs(status),
    queryFn: () => api.get<Job[]>(`${V1}/jobs`, { query: { status } }),
    placeholderData: keepPreviousData,
  });
}

export function useJob(id: string) {
  return useQuery({ queryKey: qk.job(id), queryFn: () => api.get<Job>(`${V1}/jobs/${id}`), enabled: !!id });
}

export function useCreateJob() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: JobInput) => api.post<Job>(`${V1}/jobs`, body),
    onSuccess: (job) => {
      qc.setQueryData(qk.job(job.id), job);
      void qc.invalidateQueries({ queryKey: qk.jobsAll });
    },
  });
}

export function useUpdateJob(id: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (patch: Partial<JobInput>) => api.patch<Job>(`${V1}/jobs/${id}`, patch),
    onSuccess: (job) => {
      qc.setQueryData(qk.job(id), job);
      void qc.invalidateQueries({ queryKey: qk.jobsAll });
    },
  });
}

export function useTransitionJob(id: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (status: JobStatus) => api.post<Job>(`${V1}/jobs/${id}/transitions`, { status }),
    onSuccess: (job) => {
      qc.setQueryData(qk.job(id), job);
      void qc.invalidateQueries({ queryKey: qk.jobsAll });
    },
  });
}

export function useRubrics(jobId: string) {
  return useQuery({ queryKey: qk.rubrics(jobId), queryFn: () => api.get<Rubric[]>(`${V1}/jobs/${jobId}/rubrics`) });
}

export function useSaveRubric(jobId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, body }: { id?: string; body: RubricInput }) =>
      id ? api.put<Rubric>(`${V1}/rubrics/${id}`, body) : api.post<Rubric>(`${V1}/jobs/${jobId}/rubrics`, body),
    onSuccess: (saved) => {
      // An edit of a frozen version returns a new one: show it immediately.
      qc.setQueryData<Rubric[]>(qk.rubrics(jobId), (old) => [...(old ?? []).filter((r) => r.id !== saved.id), saved]);
      void qc.invalidateQueries({ queryKey: qk.rubrics(jobId) });
    },
  });
}

export function useActivateRubric(jobId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => api.post<Rubric>(`${V1}/rubrics/${id}/activate`),
    onSuccess: () => void qc.invalidateQueries({ queryKey: qk.rubrics(jobId) }),
  });
}

// ------------------------------------------------------------------ documents

export function useDocuments(jobId: string) {
  return useQuery({
    queryKey: qk.documents(jobId),
    queryFn: () => api.get<DocumentOut[]>(`${V1}/jobs/${jobId}/documents`),
    // Poll while anything is still being parsed or indexed (FR-B-10).
    refetchInterval: (q) =>
      q.state.data?.some((d) => !["indexed", "failed"].includes(d.status)) ? 2500 : false,
  });
}

export function useUploadDocument(jobId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ file, kind, trust }: { file: File; kind: DocumentKind; trust: TrustLevel }) => {
      const form = new FormData();
      form.set("file", file);
      form.set("kind", kind);
      form.set("trust_level", trust);
      return api.upload<UploadOut>(`${V1}/jobs/${jobId}/documents`, form);
    },
    onSuccess: () => void qc.invalidateQueries({ queryKey: qk.documents(jobId) }),
  });
}

export function useReindexDocument(jobId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => api.post<DocumentOut>(`${V1}/documents/${id}/reindex`),
    onSuccess: () => void qc.invalidateQueries({ queryKey: qk.documents(jobId) }),
  });
}

export const documentDownloadUrl = (id: string) =>
  api.get<{ url: string; expires_in: number }>(`${V1}/documents/${id}/download`);

export const searchJob = (jobId: string, query: string, rerank: boolean) =>
  api.post<SearchHit[]>(`${V1}/jobs/${jobId}/search`, { query, rerank, trusted_only: false });

// ------------------------------------------------------------------ applications

export function usePipeline(jobId: string, stage: ApplicationStage | undefined, sort: "recent" | "score") {
  return useInfiniteQuery({
    queryKey: qk.pipeline(jobId, stage, sort),
    initialPageParam: null as string | null,
    queryFn: ({ pageParam }) =>
      api.get<PipelinePage>(`${V1}/jobs/${jobId}/applications`, {
        query: { stage, sort, cursor: pageParam, limit: 25 },
      }),
    getNextPageParam: (last) => last.next_cursor,
  });
}

export function useStageCounts(jobId: string) {
  return useQuery({
    queryKey: qk.stageCounts(jobId),
    queryFn: () => api.get<StageCounts>(`${V1}/jobs/${jobId}/stage-counts`),
  });
}

export function useImportCandidates(jobId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (file: File) => {
      const form = new FormData();
      form.set("file", file);
      return api.upload<Application[]>(`${V1}/jobs/${jobId}/applications/import`, form);
    },
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: qk.pipelineAll(jobId) });
      void qc.invalidateQueries({ queryKey: qk.stageCounts(jobId) });
    },
  });
}

export function useApplication(id: string) {
  return useQuery({ queryKey: qk.application(id), queryFn: () => api.get<Application>(`${V1}/applications/${id}`) });
}

export function useInvites(appId: string) {
  return useQuery({ queryKey: qk.invites(appId), queryFn: () => api.get<Invite[]>(`${V1}/applications/${appId}/invites`) });
}

function useInvalidateApplication(appId: string) {
  const qc = useQueryClient();
  return () => {
    for (const key of [qk.application(appId), qk.invites(appId), qk.sessions(appId), qk.scorecard(appId)]) {
      void qc.invalidateQueries({ queryKey: key });
    }
    void qc.invalidateQueries({ queryKey: ["pipeline"] });
    void qc.invalidateQueries({ queryKey: ["stage-counts"] });
    void qc.invalidateQueries({ queryKey: ["audit"] });
  };
}

export function useIssueInvite(appId: string) {
  const invalidate = useInvalidateApplication(appId);
  return useMutation({
    mutationFn: () => api.post<InviteIssued>(`${V1}/applications/${appId}/invites`),
    onSuccess: invalidate,
  });
}

export function useRevokeInvite(appId: string) {
  const invalidate = useInvalidateApplication(appId);
  return useMutation({
    mutationFn: (inviteId: string) => api.post<Invite>(`${V1}/invites/${inviteId}/revoke`),
    onSuccess: invalidate,
  });
}

export function useSessions(appId: string) {
  return useQuery({
    queryKey: qk.sessions(appId),
    queryFn: () => api.get<Session[]>(`${V1}/applications/${appId}/sessions`),
    refetchInterval: (q) =>
      q.state.data?.some((s) => ["pending", "active", "disconnected"].includes(s.status) || s.recording_status === "finalizing")
        ? 5000
        : false,
  });
}

export function useTranscript(sessionId: string | undefined) {
  return useQuery({
    queryKey: qk.transcript(sessionId ?? "none"),
    queryFn: () => api.get<Turn[]>(`${V1}/sessions/${sessionId}/transcript`),
    enabled: !!sessionId,
  });
}

export const fetchRecording = (sessionId: string) => api.get<Recording>(`${V1}/sessions/${sessionId}/recording`);

export function useAbortSession(appId: string) {
  const invalidate = useInvalidateApplication(appId);
  return useMutation({
    mutationFn: ({ sessionId, reason }: { sessionId: string; reason: string }) =>
      api.post<Session>(`${V1}/sessions/${sessionId}/abort`, { reason }),
    onSuccess: invalidate,
  });
}

export function useGradeSession(appId: string) {
  const invalidate = useInvalidateApplication(appId);
  return useMutation({
    mutationFn: (sessionId: string) => api.post<{ status: string }>(`${V1}/sessions/${sessionId}/grade`),
    onSuccess: invalidate,
  });
}

// ------------------------------------------------------------------ reviews

export function useScorecard(appId: string) {
  return useQuery({
    queryKey: qk.scorecard(appId),
    queryFn: () => api.get<Scorecard>(`${V1}/applications/${appId}/scorecard`),
    refetchInterval: (q) => {
      const s = q.state.data;
      const grading = s?.run && ["queued", "running"].includes(s.run.status);
      const recording = s?.session && ["pending", "finalizing"].includes(s.session.recording_status) && s.session.effective_mode === "voice";
      const live = s?.session && ["pending", "active", "disconnected"].includes(s.session.status);
      return grading || recording || live ? 4000 : false;
    },
  });
}

export function useRetryRun(appId: string) {
  const invalidate = useInvalidateApplication(appId);
  return useMutation({
    mutationFn: (runId: string) => api.post<{ status: string }>(`${V1}/grading-runs/${runId}/retry`),
    onSuccess: invalidate,
  });
}

export function useDecide(appId: string) {
  const invalidate = useInvalidateApplication(appId);
  return useMutation({
    mutationFn: (body: DecisionInput) => api.post<DecisionOut>(`${V1}/applications/${appId}/decision`, body),
    onSuccess: invalidate,
  });
}

export function useOverride(appId: string) {
  const invalidate = useInvalidateApplication(appId);
  return useMutation({
    mutationFn: ({ scoreId, verdict, reason }: { scoreId: string; verdict: CriterionVerdict; reason: string }) =>
      api.post<OverrideCreated>(`${V1}/criterion-scores/${scoreId}/override`, { verdict, reason }),
    onSuccess: invalidate,
  });
}

export function useDecisionRecord(appId: string, enabled: boolean) {
  return useQuery({
    queryKey: qk.decisionRecord(appId),
    queryFn: () => api.get<DecisionRecord>(`${V1}/applications/${appId}/decision-record`),
    enabled,
  });
}

export function useAudit(entityType: string, entityId: string, enabled = true) {
  return useQuery({
    queryKey: qk.audit(entityType, entityId),
    queryFn: () => api.get<AuditEntry[]>(`${V1}/audit`, { query: { entity_type: entityType, entity_id: entityId } }),
    enabled,
  });
}

// ------------------------------------------------------------------ assistant

export function useConversations() {
  return useQuery({ queryKey: qk.conversations, queryFn: () => api.get<Conversation[]>(`${V1}/assistant/conversations`) });
}

export function useCreateConversation() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: { job_id?: string | null; title?: string | null }) =>
      api.post<Conversation>(`${V1}/assistant/conversations`, body),
    onSuccess: () => void qc.invalidateQueries({ queryKey: qk.conversations }),
  });
}

export function useMessages(conversationId: string | undefined) {
  return useQuery({
    queryKey: qk.messages(conversationId ?? "none"),
    queryFn: () => api.get<Message[]>(`${V1}/assistant/conversations/${conversationId}/messages`),
    enabled: !!conversationId,
  });
}

/** `locale` is the UI language: the reply follows the question's language, and this when it cannot tell. */
export const askAssistant = (conversationId: string, question: string, locale: string) =>
  api.post<Message>(`${V1}/assistant/conversations/${conversationId}/messages`, { question, locale });
