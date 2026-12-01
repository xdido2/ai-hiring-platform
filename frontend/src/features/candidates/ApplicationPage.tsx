import { useEffect, useRef } from "react";
import { useTranslation } from "react-i18next";
import { Link, useParams, useSearchParams } from "react-router";
import { useApplication, useJob, useScorecard, useTranscript } from "@/api/staff";
import { ErrorPanel, LoadingRows } from "@/components/states";
import { stageTone } from "@/components/tones";
import { Pill } from "@/components/ui/pill";
import { AuditSheet } from "@/features/audit/AuditSheet";
import { PlaybackProvider, usePlayback } from "@/features/review-player/playback";
import { SessionPlayer } from "@/features/review-player/SessionPlayer";
import { Transcript } from "@/features/review-player/Transcript";
import { DecisionPanel } from "@/features/scorecard/DecisionPanel";
import { Scorecard } from "@/features/scorecard/Scorecard";
import { CvProfile } from "./CvProfile";
import { DecisionRecordSheet } from "./DecisionRecordSheet";
import { InvitesPanel } from "./InvitesPanel";
import { SessionsPanel } from "./SessionsPanel";

export function ApplicationPage() {
  return (
    <PlaybackProvider>
      <ApplicationView />
    </PlaybackProvider>
  );
}

function ApplicationView() {
  const { t } = useTranslation();
  const { applicationId = "" } = useParams();
  const app = useApplication(applicationId);
  const card = useScorecard(applicationId);
  const job = useJob(app.data?.job_id ?? "");
  const session = card.data?.session ?? null;
  const transcript = useTranscript(session?.id);

  if (app.isPending || card.isPending) return <LoadingRows rows={6} />;
  if (app.isError) return <ErrorPanel error={app.error} onRetry={() => void app.refetch()} />;
  if (card.isError) return <ErrorPanel error={card.error} onRetry={() => void card.refetch()} />;

  const a = app.data;
  const s = card.data;
  const turns = transcript.data ?? [];

  return (
    <div className="flex flex-col gap-8">
      <div className="flex flex-col gap-4">
        <Link to={`/jobs/${a.job_id}/candidates`} className="w-fit text-sm text-ink-soft hover:text-ink">
          {t("application.backTo", { job: job.data?.title ?? "…" })}
        </Link>
        <div className="flex flex-wrap items-end justify-between gap-4">
          <div className="flex flex-wrap items-center gap-4">
            <h1 className="font-serif text-[2.1rem] font-medium leading-tight tracking-tight">{s.candidate_name}</h1>
            <Pill tone={stageTone[s.stage]} dot>
              {t(`enums.stage.${s.stage}`)}
            </Pill>
          </div>
          <div className="flex items-center gap-1">
            <DecisionRecordSheet appId={a.id} />
            <AuditSheet entityType="application" entityId={a.id} />
          </div>
        </div>
      </div>

      <div className="grid gap-10 xl:grid-cols-[minmax(0,1.15fr)_minmax(0,1fr)]">
        <div className="flex min-w-0 flex-col gap-10">
          <div className="grid gap-8 rounded-panel border border-line bg-surface/60 p-5 sm:grid-cols-2">
            <InvitesPanel app={a} />
            <SessionsPanel appId={a.id} />
          </div>
          <Scorecard data={s} />
          <DecisionPanel data={s} />
          {session && <CvProfile app={a} />}
        </div>

        <aside className="flex min-w-0 flex-col gap-5 xl:sticky xl:top-24 xl:self-start">
          {session ? (
            <>
              <SessionPlayer session={session} turns={turns} />
              <SeekFromUrl />
              {turns.length > 0 && <Transcript turns={turns} />}
            </>
          ) : (
            <CvProfile app={a} />
          )}
        </aside>
      </div>
    </div>
  );
}

/** `?t=83400` from an assistant citation opens the page at that moment. */
function SeekFromUrl() {
  const [params] = useSearchParams();
  const store = usePlayback();
  const done = useRef(false);
  const at = Number(params.get("t"));
  useEffect(() => {
    if (done.current || !Number.isFinite(at) || at <= 0) return;
    const id = window.setInterval(() => {
      if (store.hasAudio()) {
        store.seek(at, { play: false });
        done.current = true;
        window.clearInterval(id);
      }
    }, 300);
    return () => window.clearInterval(id);
  }, [at, store]);
  return null;
}
