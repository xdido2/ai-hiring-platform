import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, NavLink, Outlet, useParams } from "react-router";
import { toast } from "sonner";
import { useJob, useTransitionJob } from "@/api/staff";
import type { JobStatus } from "@/api/types";
import { useCan } from "@/app/StaffLayout";
import { ErrorPanel, LoadingRows } from "@/components/states";
import { jobStatusTone } from "@/components/tones";
import { Button } from "@/components/ui/button";
import { Dialog, DialogClose, DialogContent } from "@/components/ui/dialog";
import { Pill } from "@/components/ui/pill";
import { cn } from "@/lib/cn";
import { errorText } from "@/lib/errors";

// The legal moves, mirrored from domain/lifecycle.py JOB_TRANSITIONS.
const NEXT: Record<JobStatus, { to: JobStatus; label: "open" | "pause" | "resume" }[]> = {
  draft: [{ to: "open", label: "open" }],
  open: [{ to: "paused", label: "pause" }],
  paused: [{ to: "open", label: "resume" }],
  closed: [],
};

const TABS = ["candidates", "rubric", "documents", "overview"] as const;

export function JobLayout() {
  const { t } = useTranslation();
  const { jobId = "" } = useParams();
  const job = useJob(jobId);
  const can = useCan();
  const transition = useTransitionJob(jobId);
  const [confirmClose, setConfirmClose] = useState(false);

  if (job.isPending) return <LoadingRows rows={3} />;
  if (job.isError) return <ErrorPanel error={job.error} onRetry={() => void job.refetch()} />;
  const j = job.data;

  function move(to: JobStatus) {
    transition.mutate(to, {
      onSuccess: (updated) => {
        toast(t("jobs.lifecycle.moved", { status: t(`enums.jobStatus.${updated.status}`) }));
        setConfirmClose(false);
      },
      onError: (err) => toast.error(errorText(t, err)),
    });
  }

  return (
    <div className="flex flex-col gap-8">
      <div className="flex flex-col gap-4">
        <Link to="/jobs" className="w-fit text-sm text-ink-soft hover:text-ink">
          {t("jobs.title")}
        </Link>
        <div className="flex flex-wrap items-end justify-between gap-4">
          <div className="flex flex-wrap items-center gap-4">
            <h1 className="font-serif text-[2rem] font-medium leading-tight tracking-tight">{j.title}</h1>
            <Pill tone={jobStatusTone[j.status]} dot>
              {t(`enums.jobStatus.${j.status}`)}
            </Pill>
          </div>
          {can.write && j.status !== "closed" && (
            <div className="flex items-center gap-3">
              {NEXT[j.status].map((n) => (
                <Button key={n.to} variant={n.to === "open" ? "primary" : "secondary"} pending={transition.isPending && transition.variables === n.to} onClick={() => move(n.to)}>
                  {t(`jobs.lifecycle.${n.label}`)}
                </Button>
              ))}
              <Dialog open={confirmClose} onOpenChange={setConfirmClose}>
                <Button variant="quiet" onClick={() => setConfirmClose(true)}>
                  {t("jobs.lifecycle.close")}
                </Button>
                <DialogContent
                  title={t("jobs.lifecycle.close")}
                  description={t("jobs.lifecycle.closeConfirm")}
                  closeLabel={t("common.close")}
                  footer={
                    <>
                      <DialogClose asChild>
                        <Button>{t("common.cancel")}</Button>
                      </DialogClose>
                      <Button variant="danger" pending={transition.isPending} onClick={() => move("closed")}>
                        {t("jobs.lifecycle.close")}
                      </Button>
                    </>
                  }
                >
                  <p className="text-ink-soft">{j.title}</p>
                </DialogContent>
              </Dialog>
            </div>
          )}
        </div>
      </div>

      <nav className="-mt-2 flex gap-7 border-b border-line">
        {TABS.map((tab) => (
          <NavLink
            key={tab}
            to={tab}
            className={({ isActive }) =>
              cn(
                "relative -mb-px py-3 text-[0.95rem] text-ink-soft transition-colors hover:text-ink",
                isActive && "text-ink after:absolute after:inset-x-0 after:bottom-0 after:h-0.5 after:rounded-full after:bg-rose-deep",
              )
            }
          >
            {t(`jobs.tabs.${tab}`)}
          </NavLink>
        ))}
      </nav>

      <Outlet context={{ job: j }} />
    </div>
  );
}
