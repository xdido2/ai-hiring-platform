import { useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import { useOutletContext } from "react-router";
import { toast } from "sonner";
import { ArrowDown, ArrowUp, Plus, Trash2 } from "lucide-react";
import { useActivateRubric, useRubrics, useSaveRubric } from "@/api/staff";
import type { CriterionKind, Job, Rubric, RubricInput } from "@/api/types";
import { useCan } from "@/app/StaffLayout";
import { EmptyState, ErrorPanel, LoadingRows } from "@/components/states";
import { Button } from "@/components/ui/button";
import { Field, Input, Select, Textarea } from "@/components/ui/field";
import { Pill } from "@/components/ui/pill";
import { cn } from "@/lib/cn";
import { errorText } from "@/lib/errors";
import { formatDate } from "@/lib/format";

interface Row {
  key: string;
  showDescription?: boolean;
  code: string;
  codeTouched: boolean;
  title: string;
  description: string;
  kind: CriterionKind;
  weightPct: string;
  maxScore: number;
  probeHint: string;
}

const KINDS: CriterionKind[] = ["required_skill", "must_check_topic", "red_flag"];
const CODE = /^[a-z][a-z0-9_]{1,62}$/;

// Cyrillic (Russian and Uzbek) to a code-safe slug, so a recruiter never has to invent codes.
const TRANSLIT: Record<string, string> = {
  а: "a", б: "b", в: "v", г: "g", д: "d", е: "e", ё: "e", ж: "zh", з: "z", и: "i", й: "y", к: "k", л: "l", м: "m",
  н: "n", о: "o", п: "p", р: "r", с: "s", т: "t", у: "u", ф: "f", х: "h", ц: "ts", ч: "ch", ш: "sh", щ: "sch",
  ъ: "", ы: "y", ь: "", э: "e", ю: "yu", я: "ya", ў: "o", қ: "q", ғ: "g", ҳ: "h",
};

export function slugify(title: string, fallback: string) {
  const s = title
    .toLowerCase()
    .split("")
    .map((ch) => TRANSLIT[ch] ?? ch)
    .join("")
    .replace(/[ʻʼ'‘’`]/g, "")
    .replace(/[^a-z0-9]+/g, "_")
    .replace(/^_+|_+$/g, "")
    .replace(/^[0-9_]+/, "")
    .slice(0, 40);
  return CODE.test(s) ? s : fallback;
}

let seq = 0;
const newKey = () => `row-${++seq}`;

function blankRow(kind: CriterionKind = "required_skill"): Row {
  return { key: newKey(), code: "", codeTouched: false, title: "", description: "", kind, weightPct: "", maxScore: 5, probeHint: "" };
}

function fromRubric(r: Rubric): Row[] {
  return [...r.criteria]
    .sort((a, b) => a.order_index - b.order_index)
    .map((c) => ({
      key: newKey(),
      code: c.code,
      codeTouched: true,
      title: c.title,
      description: c.description ?? "",
      kind: c.kind,
      weightPct: c.kind === "red_flag" ? "" : String(Number((Number(c.weight) * 100).toFixed(2))),
      maxScore: c.max_score,
      probeHint: c.probe_hint ?? "",
    }));
}

/** Basis points avoid float drift: 33.33 + 33.33 + 33.34 must equal exactly 100. */
function bp(pct: string) {
  const n = Number(pct.replace(",", "."));
  return Number.isFinite(n) ? Math.round(n * 100) : NaN;
}

function toInput(rows: Row[], threshold: string, notes: string): RubricInput {
  return {
    pass_threshold: threshold.trim() ? (bp(threshold) / 10000).toFixed(4) : null,
    scoring_notes: notes.trim() || null,
    criteria: rows.map((r, i) => ({
      code: r.code || slugify(r.title, `criterion_${i + 1}`),
      title: r.title.trim(),
      description: r.description.trim() || null,
      kind: r.kind,
      // Red flags are outside the weighted total; the API still wants a positive weight.
      weight: r.kind === "red_flag" ? "0.0100" : (bp(r.weightPct) / 10000).toFixed(4),
      max_score: r.maxScore,
      probe_hint: r.probeHint.trim() || null,
      order_index: i,
    })),
  };
}

function pickDefault(rubrics: Rubric[]) {
  const byVersion = [...rubrics].sort((a, b) => b.version - a.version);
  return byVersion.find((r) => r.status === "draft") ?? byVersion.find((r) => r.status === "active") ?? byVersion[0];
}

function percentOf(value: string | null) {
  return value ? String(Number((Number(value) * 100).toFixed(2))) : "";
}

/** Picks the version; the editor below is keyed by it, so switching versions starts from that version's data. */
export function RubricTab() {
  const { t } = useTranslation();
  const { job } = useOutletContext<{ job: Job }>();
  const can = useCan();
  const rubrics = useRubrics(job.id);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const list = useMemo(() => [...(rubrics.data ?? [])].sort((a, b) => b.version - a.version), [rubrics.data]);
  const selected = selectedId === "new" ? null : (list.find((r) => r.id === selectedId) ?? pickDefault(list) ?? null);
  const editable = can.write && job.status !== "closed";

  if (rubrics.isPending) return <LoadingRows />;
  if (rubrics.isError) return <ErrorPanel error={rubrics.error} onRetry={() => void rubrics.refetch()} />;

  if (list.length === 0 && selectedId !== "new") {
    return (
      <EmptyState
        action={
          editable ? (
            <Button variant="primary" onClick={() => setSelectedId("new")}>
              {t("rubric.createFirst")}
            </Button>
          ) : undefined
        }
      >
        {t("rubric.empty")}
      </EmptyState>
    );
  }

  return (
    <RubricEditor
      key={selected?.id ?? "new"}
      job={job}
      rubric={selected}
      list={list}
      editable={editable}
      onSelect={setSelectedId}
    />
  );
}

function RubricEditor({
  job,
  rubric,
  list,
  editable,
  onSelect,
}: {
  job: Job;
  rubric: Rubric | null;
  list: Rubric[];
  editable: boolean;
  onSelect: (id: string) => void;
}) {
  const { t } = useTranslation();
  const save = useSaveRubric(job.id);
  const activate = useActivateRubric(job.id);
  const [rows, setRows] = useState<Row[]>(() => (rubric ? fromRubric(rubric) : [blankRow(), blankRow(), blankRow("must_check_topic")]));
  const [threshold, setThreshold] = useState(() => percentOf(rubric?.pass_threshold ?? null));
  const [notes, setNotes] = useState(rubric?.scoring_notes ?? "");
  const [dirty, setDirty] = useState(rubric === null);
  const selected = rubric;
  const selectedId = rubric ? rubric.id : "new";
  const total = rows.filter((r) => r.kind !== "red_flag").reduce((s, r) => s + (bp(r.weightPct) || 0), 0);
  const weightsOk = total === 10000;
  const invalid =
    rows.length === 0 ||
    rows.some((r) => !r.title.trim() || (r.kind !== "red_flag" && !(bp(r.weightPct) > 0)) || (r.code && !CODE.test(r.code)));

  function update(key: string, patch: Partial<Row>) {
    setDirty(true);
    setRows((prev) =>
      (prev ?? []).map((r) => {
        if (r.key !== key) return r;
        const next = { ...r, ...patch };
        if (patch.title !== undefined && !r.codeTouched) next.code = slugify(patch.title, "");
        return next;
      }),
    );
  }

  function move(key: string, dir: -1 | 1) {
    setDirty(true);
    setRows((prev) => {
      const arr = [...(prev ?? [])];
      const i = arr.findIndex((r) => r.key === key);
      const j = i + dir;
      if (i < 0 || j < 0 || j >= arr.length) return arr;
      [arr[i], arr[j]] = [arr[j]!, arr[i]!];
      return arr;
    });
  }

  function submit() {
    const id = selected?.id;
    save.mutate(
      { id, body: toInput(rows, threshold, notes) },
      {
        onSuccess: (saved) => {
          setDirty(false);
          toast(t("common.saved"));
          if (saved.id !== selected?.id) onSelect(saved.id);
        },
        onError: (err) => toast.error(errorText(t, err)),
      },
    );
  }

  function makeActive(id: string) {
    activate.mutate(id, {
      onSuccess: () => toast(t("rubric.activated")),
      onError: (err) => toast.error(errorText(t, err)),
    });
  }

  const status = selectedId === "new" ? "draft" : selected?.status;
  const frozen = status === "active" || status === "archived";

  return (
    <div className="grid gap-10 lg:grid-cols-[minmax(0,1fr)_15rem]">
      <div className="flex flex-col gap-6">
        <p className="max-w-2xl text-ink-soft">{t("rubric.lead")}</p>
        {frozen && editable && (
          <p className="rounded-panel bg-sky-soft px-4 py-3 text-sm text-sky-deep">{t("rubric.editActiveNotice")}</p>
        )}

        <ol className="flex flex-col gap-4">
          {(rows ?? []).map((row, i) => (
            <li key={row.key} className="rounded-panel border border-line bg-surface p-5">
              <fieldset disabled={!editable} className="grid gap-4 sm:grid-cols-[minmax(0,1fr)_14.5rem_6.5rem]">
                <Field label={t("rubric.criterion.title")} className="sm:col-span-1">
                  {(id) => <Input id={id} value={row.title} onChange={(e) => update(row.key, { title: e.target.value })} />}
                </Field>
                <Field label={t("rubric.criterion.kind")}>
                  {(id) => (
                    <Select id={id} value={row.kind} onChange={(e) => update(row.key, { kind: e.target.value as CriterionKind })}>
                      {KINDS.map((k) => (
                        <option key={k} value={k}>
                          {t(`enums.kind.${k}`)}
                        </option>
                      ))}
                    </Select>
                  )}
                </Field>
                {row.kind === "red_flag" ? (
                  <div className="flex items-end pb-2 text-sm text-ink-faint">—</div>
                ) : (
                  <Field label={t("rubric.criterion.weight")}>
                    {(id) => (
                      <Input
                        id={id}
                        inputMode="decimal"
                        className="tabular"
                        value={row.weightPct}
                        onChange={(e) => update(row.key, { weightPct: e.target.value })}
                      />
                    )}
                  </Field>
                )}
                <Field label={t("rubric.criterion.probeHint")} optional={t("common.optional")} className="sm:col-span-2">
                  {(id) => (
                    <Input
                      id={id}
                      placeholder={t("rubric.criterion.probePlaceholder")}
                      value={row.probeHint}
                      onChange={(e) => update(row.key, { probeHint: e.target.value })}
                    />
                  )}
                </Field>
                <Field label={t("rubric.criterion.maxScore")}>
                  {(id) => (
                    <Input
                      id={id}
                      type="number"
                      min={1}
                      max={10}
                      className="tabular"
                      value={row.maxScore}
                      onChange={(e) => update(row.key, { maxScore: Math.max(1, Math.min(10, Number(e.target.value) || 1)) })}
                    />
                  )}
                </Field>
                {(row.description || row.showDescription) && (
                  <Field label={t("rubric.criterion.description")} optional={t("common.optional")} className="sm:col-span-3">
                    {(id) => (
                      <Textarea
                        id={id}
                        rows={2}
                        className="min-h-16"
                        autoFocus={row.showDescription && !row.description}
                        value={row.description}
                        onChange={(e) => update(row.key, { description: e.target.value })}
                      />
                    )}
                  </Field>
                )}
              </fieldset>
              <div className="mt-4 flex flex-wrap items-center gap-x-4 gap-y-2 text-sm">
                <label className="flex items-center gap-2 text-ink-soft">
                  {t("rubric.criterion.code")}
                  <input
                    disabled={!editable}
                    value={row.code}
                    onChange={(e) => update(row.key, { code: e.target.value.toLowerCase(), codeTouched: true })}
                    aria-invalid={!!row.code && !CODE.test(row.code)}
                    className="w-44 rounded-[8px] border border-transparent bg-sunken px-2 py-1 text-ink aria-invalid:border-clay"
                    title={t("rubric.criterion.codeHint")}
                  />
                </label>
                {editable && !row.description && !row.showDescription && (
                  <Button size="sm" variant="link" onClick={() => setRows((prev) => (prev ?? []).map((r) => (r.key === row.key ? { ...r, showDescription: true } : r)))}>
                    {t("rubric.criterion.description")}
                  </Button>
                )}
                {row.kind === "red_flag" && <span className="text-ink-soft">{t("rubric.redFlagNote")}</span>}
                {editable && (
                  <div className="ml-auto flex gap-1">
                    <Button size="icon-sm" variant="quiet" disabled={i === 0} onClick={() => move(row.key, -1)} aria-label={t("rubric.criterion.moveUp")}>
                      <ArrowUp />
                    </Button>
                    <Button
                      size="icon-sm"
                      variant="quiet"
                      disabled={i === (rows?.length ?? 0) - 1}
                      onClick={() => move(row.key, 1)}
                      aria-label={t("rubric.criterion.moveDown")}
                    >
                      <ArrowDown />
                    </Button>
                    <Button
                      size="icon-sm"
                      variant="quiet"
                      disabled={(rows?.length ?? 0) <= 1}
                      onClick={() => {
                        setDirty(true);
                        setRows((prev) => (prev ?? []).filter((r) => r.key !== row.key));
                      }}
                      aria-label={t("rubric.criterion.remove")}
                    >
                      <Trash2 />
                    </Button>
                  </div>
                )}
              </div>
            </li>
          ))}
        </ol>

        {editable && (
          <Button
            variant="quiet"
            className="w-fit"
            onClick={() => {
              setDirty(true);
              setRows((prev) => [...(prev ?? []), blankRow()]);
            }}
          >
            <Plus />
            {t("rubric.addCriterion")}
          </Button>
        )}

        <div className="grid gap-6 sm:grid-cols-[15rem_minmax(0,1fr)]">
          <Field label={t("rubric.passThreshold")} hint={t("rubric.passThresholdHint")} optional={t("common.optional")}>
            {(id, d) => (
              <Input
                id={id}
                aria-describedby={d}
                inputMode="decimal"
                placeholder="70"
                disabled={!editable}
                value={threshold}
                onChange={(e) => {
                  setDirty(true);
                  setThreshold(e.target.value);
                }}
              />
            )}
          </Field>
          <Field label={t("rubric.notes")} optional={t("common.optional")}>
            {(id) => (
              <Textarea
                id={id}
                rows={3}
                disabled={!editable}
                value={notes}
                onChange={(e) => {
                  setDirty(true);
                  setNotes(e.target.value);
                }}
              />
            )}
          </Field>
        </div>
      </div>

      <aside className="flex flex-col gap-8 lg:sticky lg:top-24 lg:self-start">
        <section>
          <h2 className="text-sm text-ink-soft">{t("rubric.weightsTotal")}</h2>
          <p className={cn("mt-1 font-serif text-4xl tabular", weightsOk ? "text-olive-deep" : "text-clay-deep")}>
            {(total / 100).toLocaleString(undefined, { maximumFractionDigits: 2 })}%
          </p>
          <div className="mt-3 h-1.5 overflow-hidden rounded-full bg-sunken">
            <div
              className={cn("h-full rounded-full transition-[width]", weightsOk ? "bg-olive" : total > 10000 ? "bg-clay" : "bg-honey")}
              style={{ width: `${Math.min(100, total / 100)}%` }}
            />
          </div>
          <p className="mt-2 text-sm text-ink-soft">
            {weightsOk
              ? t("rubric.weightsOk")
              : total > 10000
                ? t("rubric.weightsOver", { diff: `${((total - 10000) / 100).toFixed(2)}%` })
                : t("rubric.weightsOff", { diff: `${((10000 - total) / 100).toFixed(2)}%` })}
          </p>
          <p className="mt-3 text-sm text-ink-faint">{t("rubric.weightsHint")}</p>
        </section>

        {editable && (
          <div className="flex flex-col gap-2.5">
            {(dirty || selectedId === "new") && (
              <Button variant={frozen ? "secondary" : "primary"} pending={save.isPending} disabled={invalid} onClick={submit}>
                {frozen ? t("rubric.saveNewVersion") : t("rubric.saveDraft")}
              </Button>
            )}
            {status === "draft" && selected && !dirty && (
              <Button variant="olive" pending={activate.isPending} disabled={!weightsOk} onClick={() => makeActive(selected.id)}>
                {t("rubric.activate")}
              </Button>
            )}
          </div>
        )}

        {list.length > 0 && (
          <section>
            <h2 className="text-sm text-ink-soft">{t("rubric.versions")}</h2>
            <ul className="mt-2 flex flex-col">
              {list.map((r) => (
                <li key={r.id}>
                  <button
                    onClick={() => onSelect(r.id)}
                    aria-current={selected?.id === r.id && selectedId !== "new"}
                    className="flex w-full items-center justify-between gap-3 rounded-field px-3 py-2 text-left text-sm hover:bg-sunken aria-[current=true]:bg-surface"
                  >
                    <span>
                      {t("rubric.version", { version: r.version })}
                      <span className="ml-2 text-ink-faint tabular">{formatDate(r.activated_at ?? r.created_at)}</span>
                    </span>
                    <Pill tone={r.status === "active" ? "olive" : r.status === "draft" ? "sky" : "neutral"}>
                      {t(`enums.rubricStatus.${r.status}`)}
                    </Pill>
                  </button>
                </li>
              ))}
            </ul>
          </section>
        )}
      </aside>
    </div>
  );
}
