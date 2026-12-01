import { useTranslation } from "react-i18next";
import { useOutletContext } from "react-router";
import { toast } from "sonner";
import { useUpdateJob } from "@/api/staff";
import type { Job } from "@/api/types";
import { useCan } from "@/app/StaffLayout";
import { Button } from "@/components/ui/button";
import { errorText } from "@/lib/errors";
import { formatDate } from "@/lib/format";
import { JobForm } from "./JobForm";

export function JobOverview() {
  const { t } = useTranslation();
  const { job } = useOutletContext<{ job: Job }>();
  const can = useCan();
  const update = useUpdateJob(job.id);
  const applyUrl = `${window.location.origin}/apply/${job.id}`;

  return (
    <div className="grid gap-12 lg:grid-cols-[minmax(0,1fr)_20rem]">
      <JobForm
        job={job}
        readOnly={!can.write || job.status === "closed"}
        submitLabel={t("common.save")}
        pending={update.isPending}
        error={update.error ? errorText(t, update.error) : null}
        onSubmit={(input) => update.mutate(input, { onSuccess: () => toast(t("jobs.form.saved")) })}
      />
      <aside className="flex flex-col gap-8">
        <section>
          <h2 className="text-sm font-medium">{t("jobs.applyLink")}</h2>
          <div className="mt-2 flex items-center gap-2 rounded-field border border-line bg-surface p-1.5 pl-3">
            <code className="min-w-0 flex-1 truncate text-sm text-ink-soft">{applyUrl}</code>
            <Button
              size="sm"
              variant="secondary"
              onClick={() => void navigator.clipboard.writeText(applyUrl).then(() => toast(t("common.copied")))}
            >
              {t("common.copy")}
            </Button>
          </div>
          <p className="mt-2 text-sm text-ink-soft">{t("jobs.applyLinkHint")}</p>
        </section>
        <dl className="grid grid-cols-[auto_1fr] gap-x-6 gap-y-2 text-sm">
          <dt className="text-ink-soft">{t("jobs.meta.created")}</dt>
          <dd className="tabular">{formatDate(job.created_at, true)}</dd>
          {job.published_at && (
            <>
              <dt className="text-ink-soft">{t("jobs.meta.published")}</dt>
              <dd className="tabular">{formatDate(job.published_at, true)}</dd>
            </>
          )}
          {job.closed_at && (
            <>
              <dt className="text-ink-soft">{t("jobs.meta.closed")}</dt>
              <dd className="tabular">{formatDate(job.closed_at, true)}</dd>
            </>
          )}
        </dl>
      </aside>
    </div>
  );
}
