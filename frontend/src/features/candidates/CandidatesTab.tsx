import { useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useOutletContext } from "react-router";
import { toast } from "sonner";
import { Upload } from "lucide-react";
import { useImportCandidates, usePipeline, useStageCounts } from "@/api/staff";
import { STAGES, type ApplicationStage, type Job, type PipelineItem, type SessionStatus } from "@/api/types";
import { useCan } from "@/app/StaffLayout";
import { EmptyState, ErrorPanel, LoadingRows } from "@/components/states";
import { sessionTone, stageTone } from "@/components/tones";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent } from "@/components/ui/dialog";
import { Pill } from "@/components/ui/pill";
import { Tooltip } from "@/components/ui/tooltip";
import { cn } from "@/lib/cn";
import { errorText } from "@/lib/errors";
import { formatRelative, percent } from "@/lib/format";

type Sort = "recent" | "score";

export function CandidatesTab() {
  const { t } = useTranslation();
  const { job } = useOutletContext<{ job: Job }>();
  const can = useCan();
  const [stage, setStage] = useState<ApplicationStage | undefined>(undefined);
  const [sort, setSort] = useState<Sort>("recent");
  const counts = useStageCounts(job.id);
  const pipeline = usePipeline(job.id, stage, sort);
  const items = pipeline.data?.pages.flatMap((p) => p.items) ?? [];
  const total = Object.values(counts.data ?? {}).reduce((a, b) => a + (b ?? 0), 0);

  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div role="tablist" aria-label={t("application.stage")} className="flex flex-wrap gap-1.5">
          {[undefined, ...STAGES].map((s) => {
            const n = s ? counts.data?.[s] ?? 0 : total;
            return (
              <button
                key={s ?? "all"}
                role="tab"
                aria-selected={stage === s}
                onClick={() => setStage(s)}
                className={cn(
                  "flex items-center gap-2 rounded-full px-3.5 py-1.5 text-sm transition-colors",
                  stage === s ? "bg-ink text-[#f7f2f1]" : "text-ink-soft hover:bg-sunken hover:text-ink",
                )}
              >
                {s ? t(`enums.stage.${s}`) : t("candidates.all")}
                {counts.data && <span className={cn("tabular", stage === s ? "text-[#d9cccd]" : "text-ink-faint")}>{n}</span>}
              </button>
            );
          })}
        </div>
        <div className="flex items-center gap-3">
          <div role="radiogroup" aria-label="sort" className="flex rounded-full bg-sunken p-0.5">
            {(["recent", "score"] as const).map((s) => (
              <button
                key={s}
                role="radio"
                aria-checked={sort === s}
                onClick={() => setSort(s)}
                className={cn("rounded-full px-3 py-1 text-sm", sort === s ? "bg-surface text-ink" : "text-ink-soft hover:text-ink")}
              >
                {s === "recent" ? t("candidates.sortRecent") : t("candidates.sortScore")}
              </button>
            ))}
          </div>
          {can.write && job.status !== "closed" && <ImportButton jobId={job.id} />}
        </div>
      </div>

      {pipeline.isPending ? (
        <LoadingRows rows={6} />
      ) : pipeline.isError ? (
        <ErrorPanel error={pipeline.error} onRetry={() => void pipeline.refetch()} />
      ) : items.length === 0 ? (
        <EmptyState>{stage ? t("candidates.emptyStage") : t("candidates.empty")}</EmptyState>
      ) : (
        <>
          <table className="w-full border-separate border-spacing-0 text-left">
            <thead>
              <tr className="text-sm text-ink-soft">
                <th className="border-b border-line py-3 pr-4 font-normal">{t("candidates.columns.candidate")}</th>
                <th className="border-b border-line py-3 pr-4 font-normal">{t("candidates.columns.stage")}</th>
                <th className="border-b border-line py-3 pr-4 text-right font-normal">{t("candidates.columns.score")}</th>
                <th className="border-b border-line py-3 pr-4 text-right font-normal">
                  <Tooltip content={t("candidates.cvAdvisory")}>
                    <span className="cursor-help underline decoration-dotted underline-offset-4">{t("candidates.columns.cv")}</span>
                  </Tooltip>
                </th>
                <th className="border-b border-line py-3 pr-4 font-normal">{t("candidates.columns.interview")}</th>
                <th className="border-b border-line py-3 text-right font-normal">{t("candidates.columns.applied")}</th>
              </tr>
            </thead>
            <tbody>
              {items.map((item) => (
                <CandidateRow key={item.application.id} item={item} />
              ))}
            </tbody>
          </table>
          {pipeline.hasNextPage && (
            <Button className="self-center" pending={pipeline.isFetchingNextPage} onClick={() => void pipeline.fetchNextPage()}>
              {t("common.loadMore")}
            </Button>
          )}
        </>
      )}
    </div>
  );
}

function CandidateRow({ item }: { item: PipelineItem }) {
  const { t } = useTranslation();
  const a = item.application;
  const score = item.overall_score !== null ? Math.round(Number(item.overall_score)) : null;
  const session = item.session_status as SessionStatus | null;
  return (
    <tr className="group">
      <td className="border-b border-line py-3.5 pr-4">
        <Link to={`/applications/${a.id}`} className="font-medium group-hover:text-rose-deep">
          {item.candidate_name}
        </Link>
        {a.source === "bulk_import" && <span className="ml-2 text-sm text-ink-faint">{t("enums.source.bulk_import")}</span>}
      </td>
      <td className="border-b border-line py-3.5 pr-4">
        <Pill tone={stageTone[a.stage]}>{t(`enums.stage.${a.stage}`)}</Pill>
      </td>
      <td className="border-b border-line py-3.5 pr-4 text-right tabular">
        {score !== null ? <span className="text-[1.05rem] font-medium">{score}</span> : <span className="text-sm text-ink-faint">{t("candidates.noScore")}</span>}
      </td>
      <td className="border-b border-line py-3.5 pr-4 text-right text-ink-soft tabular">{percent(a.cv_match_score) ?? "—"}</td>
      <td className="border-b border-line py-3.5 pr-4">
        {session ? <Pill tone={sessionTone[session]}>{t(`enums.sessionStatus.${session}`)}</Pill> : <span className="text-ink-faint">—</span>}
      </td>
      <td className="border-b border-line py-3.5 text-right text-sm text-ink-soft tabular">{formatRelative(a.created_at)}</td>
    </tr>
  );
}

function ImportButton({ jobId }: { jobId: string }) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  const importer = useImportCandidates(jobId);

  function send(file: File | undefined) {
    if (!file) return;
    importer.mutate(file, {
      onSuccess: (created) => {
        setOpen(false);
        toast(created.length ? t("candidates.importDone", { count: created.length }) : t("candidates.importNone"));
      },
      onError: (err) => toast.error(errorText(t, err)),
    });
  }

  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <Button variant="secondary" onClick={() => setOpen(true)}>
        <Upload />
        {t("candidates.import")}
      </Button>
      <DialogContent
        title={t("candidates.importTitle")}
        description={t("candidates.importLead")}
        closeLabel={t("common.close")}
        footer={
          <Button variant="primary" pending={importer.isPending} onClick={() => input.current?.click()}>
            {t("documents.choose")}
          </Button>
        }
      >
        <pre className="rounded-field bg-sunken px-4 py-3 text-sm text-ink-soft">
          email,full_name{"\n"}aziza@example.com,Aziza Rahimova{"\n"}bekzod@example.com,Bekzod Tursunov
        </pre>
        <input
          ref={input}
          type="file"
          accept=".csv,text/csv"
          className="sr-only"
          onChange={(e) => {
            send(e.target.files?.[0]);
            e.target.value = "";
          }}
        />
      </DialogContent>
    </Dialog>
  );
}
