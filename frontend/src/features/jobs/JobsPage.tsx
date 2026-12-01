import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router";
import { Plus } from "lucide-react";
import { useJobs } from "@/api/staff";
import { JOB_STATUSES, type JobStatus } from "@/api/types";
import { useCan } from "@/app/StaffLayout";
import { EmptyState, ErrorPanel, LoadingRows, PageHeader } from "@/components/states";
import { jobStatusTone } from "@/components/tones";
import { Button } from "@/components/ui/button";
import { Pill } from "@/components/ui/pill";
import { formatRelative } from "@/lib/format";
import { cn } from "@/lib/cn";

export function JobsPage() {
  const { t } = useTranslation();
  const can = useCan();
  const [status, setStatus] = useState<JobStatus | undefined>(undefined);
  const jobs = useJobs(status);

  return (
    <div className="flex flex-col gap-8">
      <PageHeader title={t("jobs.title")}>
        {can.write && (
          <Button asChild variant="primary">
            <Link to="/jobs/new">
              <Plus />
              {t("jobs.create")}
            </Link>
          </Button>
        )}
      </PageHeader>

      <div role="tablist" aria-label={t("jobs.columns.status")} className="flex flex-wrap gap-1.5">
        {[undefined, ...JOB_STATUSES].map((s) => (
          <button
            key={s ?? "all"}
            role="tab"
            aria-selected={status === s}
            onClick={() => setStatus(s)}
            className={cn(
              "rounded-full px-3.5 py-1.5 text-sm transition-colors",
              status === s ? "bg-ink text-[#f7f2f1]" : "text-ink-soft hover:bg-sunken hover:text-ink",
            )}
          >
            {s ? t(`enums.jobStatus.${s}`) : t("jobs.filterAll")}
          </button>
        ))}
      </div>

      {jobs.isPending ? (
        <LoadingRows />
      ) : jobs.isError ? (
        <ErrorPanel error={jobs.error} onRetry={() => void jobs.refetch()} />
      ) : jobs.data.length === 0 ? (
        <EmptyState
          action={
            can.write && !status ? (
              <Button asChild variant="primary">
                <Link to="/jobs/new">{t("jobs.create")}</Link>
              </Button>
            ) : undefined
          }
        >
          {status ? t("jobs.emptyFiltered") : t("jobs.empty")}
        </EmptyState>
      ) : (
        <table className="w-full border-separate border-spacing-0 text-left">
          <thead>
            <tr className="text-sm text-ink-soft">
              <th className="border-b border-line py-3 pr-4 font-normal">{t("jobs.columns.title")}</th>
              <th className="border-b border-line py-3 pr-4 font-normal">{t("jobs.columns.status")}</th>
              <th className="border-b border-line py-3 pr-4 font-normal">{t("jobs.columns.interview")}</th>
              <th className="border-b border-line py-3 text-right font-normal">{t("jobs.columns.updated")}</th>
            </tr>
          </thead>
          <tbody>
            {jobs.data.map((job) => (
              <tr key={job.id} className="group">
                <td className="border-b border-line py-4 pr-4">
                  <Link to={`/jobs/${job.id}`} className="text-[1.05rem] font-medium group-hover:text-rose-deep">
                    {job.title}
                  </Link>
                  {job.description && <p className="mt-0.5 line-clamp-1 max-w-xl text-sm text-ink-soft">{job.description}</p>}
                </td>
                <td className="border-b border-line py-4 pr-4">
                  <Pill tone={jobStatusTone[job.status]}>{t(`enums.jobStatus.${job.status}`)}</Pill>
                </td>
                <td className="border-b border-line py-4 pr-4 text-ink-soft">
                  {t("jobs.interviewSummary", {
                    language: t(`enums.language.${job.interview_language}`),
                    mode: t(`enums.mode.${job.interview_mode}`).toLowerCase(),
                    minutes: Math.round(job.max_duration_sec / 60),
                  })}
                </td>
                <td className="border-b border-line py-4 text-right text-sm text-ink-soft tabular">{formatRelative(job.updated_at)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}
