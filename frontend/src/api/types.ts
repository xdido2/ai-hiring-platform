/**
 * Wire types, mirrored from backend/src/app/api/{v1,candidate}/schemas and
 * domain/enums.py. Decimal fields arrive as strings (pydantic serialises
 * Decimal to a JSON string), UUIDs and datetimes as strings.
 */

export type UUID = string;
export type ISODate = string;
export type DecimalString = string;

// ------------------------------------------------------------------ enums

export type UserRole = "recruiter" | "hiring_manager" | "candidate";
export type JobStatus = "draft" | "open" | "paused" | "closed";
export type InterviewLanguage = "en" | "ru" | "uz";
export type InterviewMode = "voice" | "text";
export type RubricStatus = "draft" | "active" | "archived";
export type CriterionKind = "required_skill" | "must_check_topic" | "red_flag";
export type DocumentKind = "job_spec" | "reference" | "rubric_source" | "resume";
export type DocumentStatus = "uploaded" | "parsing" | "parsed" | "indexing" | "indexed" | "failed";
export type TrustLevel = "trusted" | "untrusted";
export type ApplicationStage =
  | "applied"
  | "invited"
  | "screening_in_progress"
  | "pending_review"
  | "shortlisted"
  | "rejected";
export type ApplicationSource = "self_apply" | "bulk_import";
export type SessionStatus = "pending" | "active" | "disconnected" | "completed" | "abandoned" | "expired";
export type InterviewPhase = "intro" | "cv_probe" | "rubric_topics" | "follow_up" | "wrap_up" | "ended";
export type SessionEndReason =
  | "completed"
  | "budget_exhausted"
  | "candidate_left"
  | "timeout"
  | "error"
  | "aborted_by_recruiter";
export type RecordingStatus = "pending" | "finalizing" | "ready" | "failed";
export type TurnSpeaker = "interviewer" | "candidate" | "system";
export type GradingStatus = "queued" | "running" | "awaiting_review" | "succeeded" | "failed";
export type GradingRecommendation = "advance" | "reject" | "borderline";
export type CriterionVerdict = "met" | "partially_met" | "not_met" | "not_assessed";
export type EvidenceSource = "transcript" | "resume" | "reference_doc";
export type VerificationStatus = "verified_exact" | "verified_fuzzy" | "unverified";
export type ReviewDecision = "approve_ai" | "override_advance" | "override_reject" | "shortlist" | "reject";
export type HighlightKind = "strength" | "gap";
export type MessageRole = "user" | "assistant";
export type MessageModality = "text" | "voice";

export const JOB_STATUSES: JobStatus[] = ["draft", "open", "paused", "closed"];
export const STAGES: ApplicationStage[] = [
  "applied",
  "invited",
  "screening_in_progress",
  "pending_review",
  "shortlisted",
  "rejected",
];

// ------------------------------------------------------------------ staff

export interface TokenOut {
  access_token: string;
  token_type: string;
  expires_in: number;
}

export interface Me {
  id: UUID;
  email: string;
  full_name: string;
  role: UserRole;
  locale: string;
}

export interface Job {
  id: UUID;
  title: string;
  description: string | null;
  status: JobStatus;
  interview_language: InterviewLanguage;
  interview_mode: InterviewMode;
  interviewer_voice_id: string | null;
  interviewer_persona: string | null;
  max_turns: number;
  max_duration_sec: number;
  created_by: UUID;
  published_at: ISODate | null;
  closed_at: ISODate | null;
  created_at: ISODate;
  updated_at: ISODate;
}

export interface JobInput {
  title: string;
  description?: string | null;
  interview_language: InterviewLanguage;
  interview_mode?: InterviewMode;
  interviewer_voice_id?: string | null;
  interviewer_persona?: string | null;
  max_turns: number;
  max_duration_sec: number;
}

export interface CriterionInput {
  code: string;
  title: string;
  description?: string | null;
  kind: CriterionKind;
  weight: string;
  max_score?: number;
  probe_hint?: string | null;
  order_index?: number | null;
}

export interface RubricInput {
  pass_threshold?: string | null;
  scoring_notes?: string | null;
  criteria: CriterionInput[];
}

export interface Criterion {
  id: UUID;
  code: string;
  title: string;
  description: string | null;
  kind: CriterionKind;
  weight: DecimalString;
  max_score: number;
  probe_hint: string | null;
  order_index: number;
}

export interface Rubric {
  id: UUID;
  job_id: UUID;
  version: number;
  status: RubricStatus;
  pass_threshold: DecimalString | null;
  scoring_notes: string | null;
  created_at: ISODate;
  activated_at: ISODate | null;
  criteria: Criterion[];
}

export interface DocumentOut {
  id: UUID;
  kind: DocumentKind;
  job_id: UUID | null;
  filename: string;
  mime_type: string;
  size_bytes: number;
  trust_level: TrustLevel;
  status: DocumentStatus;
  detected_language: string | null;
  page_count: number | null;
  sanitation_report: string | null;
  error: string | null;
  created_at: ISODate;
  indexed_at: ISODate | null;
}

export interface UploadOut {
  document: DocumentOut;
  duplicate: boolean;
}

export interface SearchHit {
  chunk_id: UUID;
  document_id: UUID;
  content: string;
  section_path: string | null;
  page_from: number | null;
  kind: DocumentKind;
  trust_level: TrustLevel;
  score: number;
  rank: number;
}

/** One role from the CV, as the cv_profile schema asks the model for it. */
export interface CvRole {
  title: string;
  organization?: string;
  years?: string;
}

export interface CvProfile {
  skills?: string[];
  roles?: (CvRole | string)[];
  years_experience?: number | null;
  summary?: string;
  [key: string]: unknown;
}

export interface Application {
  id: UUID;
  job_id: UUID;
  candidate_user_id: UUID;
  stage: ApplicationStage;
  source: ApplicationSource;
  resume_document_id: UUID | null;
  cv_profile: CvProfile | null;
  probing_topics: string[] | null;
  cv_match_score: DecimalString | null;
  created_at: ISODate;
  updated_at: ISODate;
}

export interface PipelineItem {
  application: Application;
  candidate_name: string;
  overall_score: DecimalString | null;
  recommendation: string | null;
  rubric_id: UUID | null;
  grading_status: string | null;
  session_status: string | null;
}

export interface PipelinePage {
  items: PipelineItem[];
  next_cursor: string | null;
}

export type StageCounts = Partial<Record<ApplicationStage, number>>;

export interface Invite {
  id: UUID;
  application_id: UUID;
  expires_at: ISODate;
  consumed_at: ISODate | null;
  revoked_at: ISODate | null;
  created_at: ISODate;
}

export interface InviteIssued {
  invite: Invite;
  token: string;
  link: string;
  /** The candidate's address when the invitation email went out; null when mail is off or failed. */
  emailed_to?: string | null;
}

export interface WordTiming {
  w: string;
  s: number;
  e: number;
  p?: number;
}

export interface Turn {
  id: UUID;
  turn_index: number;
  speaker: TurnSpeaker;
  text: string | null;
  started_ms: number;
  ended_ms: number | null;
  truncated_at_ms: number | null;
  was_interrupted: boolean;
  flags: Record<string, unknown>;
  words: WordTiming[] | null;
  criterion_id: UUID | null;
  stt_confidence: DecimalString | null;
  stt_model: string | null;
  stt_tail_ms: number | null;
  llm_ttft_ms: number | null;
  tts_first_sentence_ms: number | null;
}

export interface Session {
  id: UUID;
  application_id: UUID;
  rubric_id: UUID;
  status: SessionStatus;
  phase: InterviewPhase;
  language: InterviewLanguage;
  mode: InterviewMode;
  effective_mode: InterviewMode;
  turn_count: number;
  elapsed_sec: number;
  reconnect_count: number;
  recording_status: RecordingStatus;
  end_reason: SessionEndReason | null;
  consent_at: ISODate | null;
  started_at: ISODate | null;
  ended_at: ISODate | null;
  llm_prompt_tokens: number;
  llm_completion_tokens: number;
  stt_billed_seconds: number;
  tts_characters: number;
  provider_cost_usd: DecimalString;
}

export interface Recording {
  url: string;
  expires_in: number;
  duration_ms: number | null;
}

export interface Evidence {
  id: UUID;
  source: EvidenceSource;
  quote: string;
  verification: VerificationStatus;
  turn_index: number | null;
  start_ms: number | null;
  end_ms: number | null;
  page: number | null;
  match_score: DecimalString | null;
}

export interface Override {
  verdict: CriterionVerdict;
  reason: string;
  reviewer: string;
  created_at: ISODate;
}

export interface CriterionRow {
  score_id: UUID;
  criterion_id: UUID;
  code: string;
  title: string;
  kind: CriterionKind;
  weight: DecimalString;
  ai_verdict: CriterionVerdict;
  score: DecimalString | null;
  max_score: number;
  confidence: DecimalString | null;
  needs_review: boolean;
  rationale: string | null;
  evidence: Evidence[];
  override: Override | null;
}

export interface Highlight {
  kind: HighlightKind;
  text: string;
  criterion_score_id: UUID;
}

export interface Run {
  run_id: UUID;
  status: GradingStatus;
  attempt: number;
  overall_score: DecimalString | null;
  recommendation: GradingRecommendation | null;
  summary: string | null;
  error: string | null;
  llm_model: string | null;
  prompt_version: string | null;
  temperature: DecimalString | null;
  seed: number | null;
  rubric_id: UUID;
  transcript_checksum: string | null;
  criteria: CriterionRow[];
  highlights: Highlight[];
}

export interface ScorecardSession {
  id: UUID;
  status: SessionStatus;
  end_reason: SessionEndReason | null;
  mode: InterviewMode;
  effective_mode: InterviewMode;
  reconnect_count: number;
  recording_status: RecordingStatus;
  recording_duration_ms: number | null;
  turn_count: number;
}

export interface DecisionBrief {
  decision: ReviewDecision;
  new_stage: ApplicationStage;
  reason: string;
  created_at: ISODate;
  reviewer_user_id: UUID;
}

export interface Scorecard {
  application_id: UUID;
  candidate_name: string;
  stage: ApplicationStage;
  cv_profile: CvProfile | null;
  probing_topics: string[] | null;
  cv_match_score: DecimalString | null;
  session: ScorecardSession | null;
  run: Run | null;
  stale: boolean;
  decisions: DecisionBrief[];
}

export interface DecisionInput {
  decision: ReviewDecision;
  reason: string;
  grading_run_id?: UUID | null;
}

export interface DecisionOut {
  id: UUID;
  application_id: UUID;
  grading_run_id: UUID | null;
  reviewer_user_id: UUID;
  decision: ReviewDecision;
  previous_stage: ApplicationStage;
  new_stage: ApplicationStage;
  reason: string;
  created_at: ISODate;
}

export interface OverrideCreated {
  id: UUID;
  criterion_score_id: UUID;
  verdict: CriterionVerdict;
  reason: string;
  created_at: ISODate;
}

export interface DecisionRecord {
  application_id: UUID;
  rubric: Record<string, unknown> | null;
  transcript: Record<string, unknown>[];
  scorecard: Run | null;
  decisions: Record<string, unknown>[];
}

export interface Conversation {
  id: UUID;
  job_id: UUID | null;
  title: string | null;
  created_at: ISODate;
}

/** `interview_answer` | `cv_excerpt` | `candidate_record` | `job_overview` (older rows: other strings). */
export interface Citation {
  id: string;
  kind: string | null;
  candidate: string | null;
  application_id: UUID | null;
  session_id: UUID | null;
  start_ms: number | null;
  page: number | null;
  job_id?: UUID | null;
  job_title?: string | null;
}

/** What an assistant reply rests on; null for the recruiter's own messages. */
export type AssistantGrounding = "cited" | "no_source" | "conversational";

export interface Message {
  id: UUID;
  role: MessageRole;
  content: string;
  citations: Citation[] | null;
  grounding: AssistantGrounding | null;
  modality: MessageModality;
  latency_ms: number | null;
  created_at: ISODate;
}

export interface AuditEntry {
  id: UUID;
  actor_user_id: UUID | null;
  actor_role: string | null;
  action: string;
  entity_type: string;
  entity_id: UUID | null;
  payload: Record<string, unknown> | null;
  created_at: ISODate;
}

// ------------------------------------------------------------------ candidate

export interface JobPublic {
  id: UUID;
  title: string;
  description: string | null;
  interview_language: InterviewLanguage;
  interview_mode: InterviewMode;
  max_duration_min: number;
}

export interface ApplicationReceipt {
  application_id: UUID;
  job_title: string;
  status: string;
}

export interface InvitePreflight {
  job_title: string;
  interview_language: InterviewLanguage;
  interview_mode: InterviewMode;
  max_duration_min: number;
  consent_text: string;
  /** The consent in every interview language; the candidate consents in the one they pick. */
  consent_texts?: Partial<Record<InterviewLanguage, string>>;
  consent_version: string;
  processor: string;
  in_progress: boolean;
}

export interface SessionStart {
  session_id: UUID;
  session_token: string;
  expires_in: number;
  ws_url: string;
  resumed: boolean;
  mode: InterviewMode;
}

export interface CandidateStatus {
  session_id: UUID;
  status: string;
  mode: InterviewMode;
  ended: boolean;
}
