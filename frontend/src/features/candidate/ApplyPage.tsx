import { useEffect, useRef, useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { useParams } from "react-router";
import { FileText } from "lucide-react";
import { applyToJob, publicJob } from "@/api/candidate";
import type { ApplicationReceipt, JobPublic } from "@/api/types";
import { Button } from "@/components/ui/button";
import { Field, Input } from "@/components/ui/field";
import { Spinner } from "@/components/ui/spinner";
import { ApiError } from "@/lib/api-client";
import { errorText } from "@/lib/errors";
import { formatBytes } from "@/lib/format";
import { suggestLanguage } from "@/lib/i18n";
import { CandidateShell } from "./CandidateShell";

const MAX = 10 * 1024 * 1024;
const TYPES = /\.(pdf|docx|txt)$/i;

export function ApplyPage() {
  const { t } = useTranslation();
  const { jobId = "" } = useParams();
  const [job, setJob] = useState<JobPublic | null>(null);
  const [closed, setClosed] = useState(false);
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [cv, setCv] = useState<File | null>(null);
  const [cvError, setCvError] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);
  const [receipt, setReceipt] = useState<ApplicationReceipt | null>(null);
  const input = useRef<HTMLInputElement>(null);

  useEffect(() => {
    publicJob(jobId)
      .then((j) => {
        setJob(j);
        suggestLanguage(j.interview_language);
      })
      .catch(() => setClosed(true));
  }, [jobId]);

  function pick(file: File | undefined) {
    if (!file) return;
    if (!TYPES.test(file.name)) return setCvError(t("candidate.apply.cvType"));
    if (file.size > MAX) return setCvError(t("candidate.apply.cvTooLarge"));
    setCvError(null);
    setCv(file);
  }

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!job || !cv) return;
    setPending(true);
    setError(null);
    try {
      setReceipt(await applyToJob({ jobId, email: email.trim(), fullName: name.trim(), cv }));
    } catch (err) {
      setError(err instanceof ApiError && err.status === 404 ? t("candidate.apply.closed") : errorText(t, err));
    } finally {
      setPending(false);
    }
  }

  if (receipt) {
    return (
      <CandidateShell>
        <h1 className="mt-10 font-serif text-[2rem] font-medium leading-tight">{t("candidate.apply.done")}</h1>
        <p className="mt-3 text-lg leading-relaxed text-ink-soft">{t("candidate.apply.doneLead", { job: receipt.job_title })}</p>
      </CandidateShell>
    );
  }

  return (
    <CandidateShell>
      {closed ? (
        <h1 className="mt-10 font-serif text-[1.9rem] font-medium">{t("candidate.apply.closed")}</h1>
      ) : !job ? (
        <p className="mt-16 flex items-center gap-3 text-ink-soft">
          <Spinner />
          {t("common.loading")}
        </p>
      ) : (
        <div className="flex flex-col gap-8">
          <div>
            <p className="text-sm text-ink-soft">{t("candidate.apply.title")}</p>
            <h1 className="mt-1 font-serif text-[2.1rem] font-medium leading-tight tracking-tight">{job.title}</h1>
            {job.description && <p className="mt-4 whitespace-pre-line leading-relaxed text-ink-soft">{job.description}</p>}
            <p className="mt-4 text-sm text-ink-soft">
              {t("candidate.apply.interview", {
                language: t(`enums.language.${job.interview_language}`).toLowerCase(),
                mode: t(`enums.mode.${job.interview_mode}`).toLowerCase(),
                minutes: job.max_duration_min,
              })}
            </p>
          </div>
          <p className="text-ink-soft">{t("candidate.apply.lead")}</p>
          <form onSubmit={submit} className="flex flex-col gap-5">
            <Field label={t("candidate.apply.name")}>
              {(id) => <Input id={id} autoComplete="name" required value={name} onChange={(e) => setName(e.target.value)} />}
            </Field>
            <Field label={t("candidate.apply.email")}>
              {(id) => <Input id={id} type="email" autoComplete="email" required value={email} onChange={(e) => setEmail(e.target.value)} />}
            </Field>
            <Field label={t("candidate.apply.cv")} hint={t("candidate.apply.cvHint")} error={cvError ?? undefined}>
              {(id, d) => (
                <div className="flex items-center gap-3">
                  <input
                    id={id}
                    ref={input}
                    type="file"
                    aria-describedby={d}
                    accept=".pdf,.docx,.txt"
                    className="sr-only"
                    onChange={(e) => pick(e.target.files?.[0])}
                  />
                  <Button type="button" variant="secondary" onClick={() => input.current?.click()}>
                    {t("candidate.apply.cvChoose")}
                  </Button>
                  {cv && (
                    <span className="flex min-w-0 items-center gap-2 text-sm text-ink-soft">
                      <FileText className="size-4 shrink-0" />
                      <span className="truncate">{cv.name}</span>
                      <span className="tabular">{formatBytes(cv.size)}</span>
                    </span>
                  )}
                </div>
              )}
            </Field>
            {error && (
              <p role="alert" className="rounded-field bg-clay-soft px-4 py-3 text-sm text-clay-deep">
                {error}
              </p>
            )}
            <div>
              <Button type="submit" variant="primary" size="lg" pending={pending} disabled={!name.trim() || !email.trim() || !cv}>
                {t("candidate.apply.submit")}
              </Button>
            </div>
          </form>
        </div>
      )}
    </CandidateShell>
  );
}
