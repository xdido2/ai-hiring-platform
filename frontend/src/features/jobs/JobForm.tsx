import { zodResolver } from "@hookform/resolvers/zod";
import { useForm, useWatch } from "react-hook-form";
import { useTranslation } from "react-i18next";
import { useEffect, useRef, useState } from "react";
import { toast } from "sonner";
import { Play, Square } from "lucide-react";
import { fetchVoicePreview } from "@/api/staff";
import { z } from "zod";
import type { InterviewLanguage, InterviewMode, Job, JobInput } from "@/api/types";
import { Button } from "@/components/ui/button";
import { Field, Input, Select, Textarea } from "@/components/ui/field";
import { cn } from "@/lib/cn";

const schema = z.object({
  title: z.string().trim().min(1).max(200),
  description: z.string().max(5000),
  interview_language: z.enum(["uz", "ru", "en"]),
  interview_mode: z.enum(["voice", "text"]),
  interviewer_voice_id: z.string().max(64),
  interviewer_persona: z.string().max(1000),
  max_turns: z.number().int().min(1).max(60),
  max_minutes: z.number().int().min(1).max(90),
});

type Values = z.infer<typeof schema>;

// omnivoice's built-in Uzbek speakers (gateway catalogue, 2026-11-27). A fixed
// list: the catalogue endpoint was cut from the backend to keep scope small.
const VOICES = [
  "akmal", "aziza", "bekzod", "bobur", "dilnoza", "doniyor", "farrux", "gulnora",
  "jasur", "javlon", "kamola", "madina", "malika", "nigora", "nodira", "otabek",
  "rustam", "sardor", "sevara", "shahnoza", "sherzod", "zarina",
] as const;

function toValues(job?: Job): Values {
  return {
    title: job?.title ?? "",
    description: job?.description ?? "",
    interview_language: job?.interview_language ?? "uz",
    interview_mode: job?.interview_mode ?? "voice",
    interviewer_voice_id: job?.interviewer_voice_id ?? "sevara",
    interviewer_persona: job?.interviewer_persona ?? "",
    max_turns: job?.max_turns ?? 12,
    max_minutes: job ? Math.round(job.max_duration_sec / 60) : 25,
  };
}

export function toInput(v: Values): JobInput {
  return {
    title: v.title.trim(),
    description: v.description.trim() || null,
    interview_language: v.interview_language as InterviewLanguage,
    interview_mode: v.interview_mode as InterviewMode,
    interviewer_voice_id: v.interview_mode === "voice" ? v.interviewer_voice_id.trim() || null : null,
    interviewer_persona: v.interviewer_persona.trim() || null,
    max_turns: v.max_turns,
    max_duration_sec: v.max_minutes * 60,
  };
}

interface Props {
  job?: Job;
  readOnly?: boolean;
  pending?: boolean;
  submitLabel: string;
  onSubmit: (input: JobInput) => void;
  error?: string | null;
}

export function JobForm({ job, readOnly, pending, submitLabel, onSubmit, error }: Props) {
  const { t } = useTranslation();
  const form = useForm<Values>({ resolver: zodResolver(schema), values: toValues(job), resetOptions: { keepDirtyValues: true } });
  const mode = useWatch({ control: form.control, name: "interview_mode" });
  const language = useWatch({ control: form.control, name: "interview_language" });
  const voiceId = useWatch({ control: form.control, name: "interviewer_voice_id" });
  const errors = form.formState.errors;

  return (
    <form onSubmit={form.handleSubmit((v) => onSubmit(toInput(v)))} className="flex max-w-2xl flex-col gap-6" noValidate>
      <fieldset disabled={readOnly} className="contents">
        <Field label={t("jobs.form.titleLabel")} error={errors.title ? " " : undefined}>
          {(id) => <Input id={id} placeholder={t("jobs.form.titlePlaceholder")} aria-invalid={!!errors.title} {...form.register("title")} />}
        </Field>

        <Field label={t("jobs.form.description")} hint={t("jobs.form.descriptionHint")} optional={t("common.optional")}>
          {(id, d) => <Textarea id={id} aria-describedby={d} rows={5} {...form.register("description")} />}
        </Field>

        <div className="grid gap-6 sm:grid-cols-2">
          <Field label={t("jobs.form.language")}>
            {(id) => (
              <Select id={id} {...form.register("interview_language")}>
                {(["uz", "ru", "en"] as const).map((l) => (
                  <option key={l} value={l}>
                    {t(`enums.language.${l}`)}
                  </option>
                ))}
              </Select>
            )}
          </Field>

          <div className="flex flex-col gap-1.5">
            <span className="text-sm font-medium">{t("jobs.form.mode")}</span>
            <div role="radiogroup" className="flex h-10 rounded-field border border-line-strong bg-surface p-1">
              {(["voice", "text"] as const).map((m) => (
                <label
                  key={m}
                  className={cn(
                    "flex flex-1 cursor-pointer items-center justify-center rounded-[7px] text-sm transition-colors has-[:focus-visible]:outline has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-rose-deep",
                    mode === m ? "bg-rose-soft text-ink" : "text-ink-soft hover:text-ink",
                  )}
                >
                  <input type="radio" value={m} className="sr-only" {...form.register("interview_mode")} />
                  {t(`enums.mode.${m}`)}
                </label>
              ))}
            </div>
            <p className="text-sm text-ink-soft">{t("jobs.form.modeHint")}</p>
          </div>
        </div>

        <div className="grid gap-6 sm:grid-cols-[9rem_10rem_minmax(0,1fr)]">
          <Field label={t("jobs.form.maxTurns")} error={errors.max_turns ? "1–60" : undefined}>
            {(id) => (
              <Input id={id} type="number" min={1} max={60} className="tabular" {...form.register("max_turns", { valueAsNumber: true })} />
            )}
          </Field>
          <Field label={t("jobs.form.maxDuration")} error={errors.max_minutes ? "1–90" : undefined}>
            {(id) => (
              <Input id={id} type="number" min={1} max={90} className="tabular" {...form.register("max_minutes", { valueAsNumber: true })} />
            )}
          </Field>
          <Field label={t("jobs.form.voice")}>
            {(id) => (
              <div className="flex items-center gap-2">
                <Select id={id} className="min-w-0 flex-1" disabled={mode === "text" || !!readOnly} {...form.register("interviewer_voice_id")}>
                  {VOICES.map((v) => (
                    <option key={v} value={v}>
                      {v.charAt(0).toUpperCase() + v.slice(1)}
                    </option>
                  ))}
                </Select>
                <VoicePreviewButton voiceId={voiceId} language={language} disabled={mode === "text"} />
              </div>
            )}
          </Field>
        </div>

        <Field label={t("jobs.form.persona")} optional={t("common.optional")}>
          {(id) => <Textarea id={id} rows={2} placeholder={t("jobs.form.personaPlaceholder")} {...form.register("interviewer_persona")} />}
        </Field>
      </fieldset>

      {error && (
        <p role="alert" className="rounded-field bg-clay-soft px-4 py-3 text-sm text-clay-deep">
          {error}
        </p>
      )}

      {!readOnly && (
        <div>
          <Button type="submit" variant="primary" pending={pending} disabled={job && !form.formState.isDirty}>
            {submitLabel}
          </Button>
        </div>
      )}
    </form>
  );
}

// Samples already fetched in this tab, per voice and language (object URLs).
const heard = new Map<string, string>();

/** Plays a fixed sentence in the chosen voice, in the job's interview language. */
function VoicePreviewButton({ voiceId, language, disabled }: { voiceId: string; language: string; disabled: boolean }) {
  const { t } = useTranslation();
  const [state, setState] = useState<"idle" | "loading" | "playing">("idle");
  const audio = useRef<HTMLAudioElement | null>(null);

  // A new voice or language stops the old sample; leaving the form stops it too.
  useEffect(() => {
    return () => {
      audio.current?.pause();
      audio.current = null;
      setState("idle");
    };
  }, [voiceId, language]);

  async function toggle() {
    if (state === "playing") {
      audio.current?.pause();
      setState("idle");
      return;
    }
    const key = `${voiceId}:${language}`;
    try {
      let url = heard.get(key);
      if (!url) {
        setState("loading");
        url = URL.createObjectURL(await fetchVoicePreview(voiceId, language));
        heard.set(key, url);
      }
      const el = new Audio(url);
      audio.current = el;
      el.onended = () => setState("idle");
      await el.play();
      setState("playing");
    } catch (err) {
      setState("idle");
      toast.error(t("jobs.form.voicePreviewFailed"));
      console.warn(err);
    }
  }

  const label = state === "playing" ? t("jobs.form.voicePreviewStop") : t("jobs.form.voicePreview");
  return (
    <Button
      type="button"
      size="icon"
      variant="quiet"
      pending={state === "loading"}
      disabled={disabled || !voiceId}
      onClick={() => void toggle()}
      aria-label={label}
      title={label}
    >
      {state === "playing" ? <Square /> : <Play />}
    </Button>
  );
}
