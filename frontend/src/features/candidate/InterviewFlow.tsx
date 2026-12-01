import { useCallback, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { resolveInvite, startSession } from "@/api/candidate";
import type { InterviewLanguage, InterviewMode, InvitePreflight } from "@/api/types";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Spinner } from "@/components/ui/spinner";
import { ApiError } from "@/lib/api-client";
import { candidateToken, loadCandidateSession, saveCandidateSession } from "@/lib/candidate-session";
import { cn } from "@/lib/cn";
import { errorText } from "@/lib/errors";
import { chooseLanguage, chosenLanguage, LANGS, suggestLanguage } from "@/lib/i18n";
import { InterviewerArt } from "@/features/interview-room/avatar/InterviewerArt";
import { InterviewRoom } from "@/features/interview-room/InterviewRoom";
import type { EndInfo, RoomState } from "@/features/interview-room/state";
import { unlockAudio } from "./audio-unlock";
import { CandidateShell } from "./CandidateShell";
import { audioSupported, DeviceCheck } from "./DeviceCheck";
import { EndScreen, type EndKind } from "./EndScreen";

type Step =
  | { kind: "loading" }
  | { kind: "missing" }
  | { kind: "gone" }
  | { kind: "failed"; error: unknown }
  | { kind: "lobby" }
  | { kind: "device" }
  | { kind: "consent" }
  | { kind: "room"; ctx: AudioContext; mode: InterviewMode }
  | { kind: "end"; end: EndKind; message?: string };

const END_KINDS = new Set(["completed", "budget_exhausted", "candidate_left", "aborted_by_recruiter", "timeout"]);

function toEnd(end: EndInfo | null, phase: RoomState["phase"]): { end: EndKind; message?: string } {
  if (phase === "elsewhere") return { end: "elsewhere" };
  if (end && END_KINDS.has(end.reason)) return { end: end.reason as EndKind, message: end.message };
  return { end: end?.reason === "closed" ? "completed" : "technical" };
}

export function InterviewFlow() {
  const { t } = useTranslation();
  const [step, setStep] = useState<Step>(() => (loadCandidateSession()?.inviteToken ? { kind: "loading" } : { kind: "missing" }));
  const [info, setInfo] = useState<InvitePreflight | null>(null);
  const [mode, setMode] = useState<InterviewMode>("voice");
  const [language, setLanguage] = useState<InterviewLanguage>("uz");
  const session = loadCandidateSession();

  useEffect(() => {
    const invite = loadCandidateSession()?.inviteToken;
    if (!invite) return;
    resolveInvite(invite)
      .then((p) => {
        setInfo(p);
        // The interview language is the candidate's call: their earlier pick,
        // else the language they chose for the site, else the job's.
        setLanguage(loadCandidateSession()?.language ?? chosenLanguage() ?? p.interview_language);
        suggestLanguage(p.interview_language);
        const stored = loadCandidateSession()?.mode;
        setMode(p.interview_mode === "text" || !audioSupported() ? "text" : (stored ?? "voice"));
        setStep({ kind: p.in_progress && candidateToken() ? "consent" : "lobby" });
      })
      .catch((err) => setStep(err instanceof ApiError && (err.status === 410 || err.status === 404) ? { kind: "gone" } : { kind: "failed", error: err }));
  }, []);

  const token = useCallback(() => candidateToken(), []);
  const renewToken = useCallback(async () => {
    const s = loadCandidateSession();
    if (!s) return null;
    try {
      const res = await startSession(s.inviteToken, s.mode ?? "voice", s.language);
      saveCandidateSession({ sessionToken: res.session_token, sessionId: res.session_id, expiresAt: Date.now() + res.expires_in * 1000, mode: res.mode });
      return res.session_token;
    } catch {
      return null;
    }
  }, []);

  const onEnded = useCallback((end: EndInfo | null, phase: RoomState["phase"]) => {
    setStep({ kind: "end", ...toEnd(end, phase) });
  }, []);

  if (step.kind === "room") {
    return <InterviewRoom audioContext={step.ctx} mode={step.mode} jobTitle={info?.job_title ?? ""} token={token} renewToken={renewToken} onEnded={onEnded} />;
  }
  if (step.kind === "end") return <EndScreen kind={step.end} message={step.message} />;

  return (
    <CandidateShell wide={step.kind === "lobby" || step.kind === "device" || step.kind === "consent"}>
      {step.kind === "loading" && (
        <p className="mt-16 flex items-center gap-3 text-ink-soft">
          <Spinner />
          {t("candidate.invite.checking")}
        </p>
      )}
      {step.kind === "missing" && <Message title={t("candidate.invite.missing")} />}
      {step.kind === "gone" && <Message title={t("candidate.invite.gone")} lead={t("candidate.invite.goneLead")} />}
      {step.kind === "failed" && <Message title={t("errors.pageTitle")} lead={errorText(t, step.error)} />}

      {info && (step.kind === "lobby" || step.kind === "device" || step.kind === "consent") && (
        <div className="grid gap-12 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.05fr)] lg:items-start">
          <div className="flex flex-col gap-8">
            <div>
              <Steps current={step.kind} voice={mode === "voice"} />
              <h1 className="mt-6 font-serif text-[2.1rem] font-medium leading-tight tracking-tight">{t("candidate.invite.title", { job: info.job_title })}</h1>
              {info.in_progress && <p className="mt-3 rounded-field bg-sky-soft px-4 py-2.5 text-sky-deep">{t("candidate.invite.inProgress")}</p>}
            </div>

            {step.kind === "lobby" && (
              <Lobby
                info={info}
                mode={mode}
                setMode={setMode}
                language={language}
                setLanguage={(l) => {
                  setLanguage(l);
                  saveCandidateSession({ language: l });
                  chooseLanguage(l); // the site follows, so the consent and the room read in it too
                }}
                onNext={() => setStep({ kind: mode === "voice" ? "device" : "consent" })}
              />
            )}
            {step.kind === "device" && (
              <DeviceCheck
                onReady={() => setStep({ kind: "consent" })}
                onUseText={() => {
                  setMode("text");
                  setStep({ kind: "consent" });
                }}
              />
            )}
            {step.kind === "consent" && (
              <Consent
                info={info}
                mode={mode}
                language={language}
                resumable={!!session?.sessionToken && info.in_progress && !!candidateToken()}
                onStart={(ctx, effective) => setStep({ kind: "room", ctx, mode: effective })}
                onUseText={() => setMode("text")}
              />
            )}
          </div>

          <figure className="relative hidden overflow-hidden rounded-tile lg:block">
            <InterviewerArt className="aspect-video w-full" title={t("room.aiLabel")} />
            <figcaption className="absolute left-4 top-4 rounded-full bg-white/90 px-3 py-1 text-sm">{t("room.aiLabel")}</figcaption>
          </figure>
        </div>
      )}
    </CandidateShell>
  );
}

function Message({ title, lead }: { title: string; lead?: string }) {
  return (
    <div className="mt-12">
      <h1 className="font-serif text-[1.9rem] font-medium leading-tight">{title}</h1>
      {lead && <p className="mt-3 text-lg leading-relaxed text-ink-soft">{lead}</p>}
    </div>
  );
}

/** A real sequence, so the steps are numbered. */
function Steps({ current, voice }: { current: string; voice: boolean }) {
  const { t } = useTranslation();
  const steps = [
    { id: "lobby", label: t("candidate.disclosure.title") },
    ...(voice ? [{ id: "device", label: t("candidate.device.title") }] : []),
    { id: "consent", label: t("candidate.consent.title") },
  ];
  const at = steps.findIndex((s) => s.id === current);
  return (
    <ol className="flex flex-wrap items-center gap-x-5 gap-y-2 text-sm">
      {steps.map((s, i) => (
        <li key={s.id} className={cn("flex items-center gap-2", i === at ? "text-ink" : i < at ? "text-olive-deep" : "text-ink-faint")}>
          <span className={cn("grid size-6 place-items-center rounded-full text-[0.75rem] tabular", i === at ? "bg-ink text-[#f7f2f1]" : i < at ? "bg-olive-soft" : "bg-sunken")}>
            {i + 1}
          </span>
          {s.label}
        </li>
      ))}
    </ol>
  );
}

function Lobby({
  info,
  mode,
  setMode,
  language,
  setLanguage,
  onNext,
}: {
  info: InvitePreflight;
  mode: InterviewMode;
  setMode: (m: InterviewMode) => void;
  language: InterviewLanguage;
  setLanguage: (l: InterviewLanguage) => void;
  onNext: () => void;
}) {
  const { t } = useTranslation();
  const facts = [
    t("candidate.disclosure.ai"),
    t("candidate.disclosure.recorded"),
    t("candidate.disclosure.duration", { minutes: info.max_duration_min }),
    t("candidate.disclosure.human"),
    t("candidate.disclosure.repeat"),
  ];
  const voiceAllowed = info.interview_mode === "voice" && audioSupported();
  return (
    <div className="flex flex-col gap-8">
      <ul className="flex flex-col gap-3">
        {facts.map((f) => (
          <li key={f} className="flex gap-3 text-[1.05rem] leading-relaxed">
            <span aria-hidden className="mt-[0.7em] size-1.5 shrink-0 rounded-full bg-rose-deep" />
            {f}
          </li>
        ))}
      </ul>
      <div className="flex flex-col gap-3">
        <p className="text-ink-soft">{t("candidate.disclosure.language")}</p>
        <div role="radiogroup" aria-label={t("candidate.disclosure.language")} className="flex w-fit rounded-full bg-sunken p-1">
          {LANGS.map((l) => (
            <button
              key={l}
              role="radio"
              aria-checked={language === l}
              onClick={() => setLanguage(l)}
              className={cn("rounded-full px-5 py-2", language === l ? "bg-surface text-ink" : "text-ink-soft hover:text-ink")}
            >
              {t(`enums.language.${l}`)}
            </button>
          ))}
        </div>
      </div>
      {voiceAllowed && (
        <div className="flex flex-col gap-3">
          <p className="text-ink-soft">{t("candidate.disclosure.text")}</p>
          <div role="radiogroup" className="flex w-fit rounded-full bg-sunken p-1">
            {(["voice", "text"] as const).map((m) => (
              <button
                key={m}
                role="radio"
                aria-checked={mode === m}
                onClick={() => {
                  setMode(m);
                  saveCandidateSession({ mode: m });
                }}
                className={cn("rounded-full px-5 py-2", mode === m ? "bg-surface text-ink" : "text-ink-soft hover:text-ink")}
              >
                {t(`enums.mode.${m}`)}
              </button>
            ))}
          </div>
        </div>
      )}
      <div>
        <Button variant="primary" size="lg" onClick={onNext}>
          {t("common.continue")}
        </Button>
      </div>
    </div>
  );
}

function Consent({
  info,
  mode,
  language,
  resumable,
  onStart,
  onUseText,
}: {
  info: InvitePreflight;
  mode: InterviewMode;
  language: InterviewLanguage;
  resumable: boolean;
  onStart: (ctx: AudioContext, mode: InterviewMode) => void;
  onUseText: () => void;
}) {
  const { t } = useTranslation();
  const [agreed, setAgreed] = useState(resumable);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<{ text: string; offerText?: boolean } | null>(null);

  async function start() {
    // The click is the user gesture that lets audio start.
    const ctx = unlockAudio();
    if (resumable && candidateToken()) {
      onStart(ctx, loadCandidateSession()?.mode ?? mode);
      return;
    }
    const s = loadCandidateSession();
    if (!s) return;
    setPending(true);
    setError(null);
    try {
      const res = await startSession(s.inviteToken, mode, language);
      saveCandidateSession({ sessionToken: res.session_token, sessionId: res.session_id, expiresAt: Date.now() + res.expires_in * 1000, mode: res.mode, language });
      onStart(ctx, res.mode);
    } catch (err) {
      setPending(false);
      if (err instanceof ApiError) {
        if (err.status === 503 && err.code === "capacity") {
          const minutes = Math.max(1, Math.round((err.retryAfter ?? 60) / 60));
          return setError({ text: t("candidate.consent.capacity", { minutes: t("common.minutes", { count: minutes }) }) });
        }
        if (err.status === 503 && err.code === "provider_unavailable") return setError({ text: t("candidate.consent.providerDown"), offerText: true });
        if (err.status === 503) return setError({ text: t("candidate.consent.notReady") });
        if (err.status === 409) return setError({ text: t("candidate.consent.alreadyOpen") });
        if (err.status === 410) return setError({ text: t("candidate.invite.gone") });
      }
      setError({ text: errorText(t, err) });
    }
  }

  return (
    <div className="flex flex-col gap-6">
      {!resumable && (
        <>
          <blockquote lang={language} className="rounded-panel border border-line bg-surface px-5 py-4 leading-relaxed">
            {info.consent_texts?.[language] ?? info.consent_text}
          </blockquote>
          <label className="flex cursor-pointer items-start gap-3 text-[1.02rem]">
            <Checkbox checked={agreed} onCheckedChange={(v) => setAgreed(v === true)} className="mt-0.5" />
            {t("candidate.consent.check")}
          </label>
          <p className="text-sm text-ink-faint">{t("candidate.consent.version", { version: info.consent_version })}</p>
        </>
      )}
      {resumable && <p className="text-ink-soft">{t("room.resumeLead")}</p>}
      {error && (
        <div role="alert" className="flex flex-col items-start gap-3 rounded-panel bg-honey-soft px-5 py-4 text-honey-deep">
          <p>{error.text}</p>
          {error.offerText && mode === "voice" && (
            <Button size="sm" variant="secondary" onClick={onUseText}>
              {t("candidate.device.useText")}
            </Button>
          )}
        </div>
      )}
      <div>
        <Button variant="primary" size="lg" disabled={!agreed} pending={pending} onClick={() => void start()}>
          {resumable ? t("candidate.consent.resume") : t("candidate.consent.start")}
        </Button>
      </div>
    </div>
  );
}
