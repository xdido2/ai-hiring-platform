import { useRef, useState, type DragEvent, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { useOutletContext } from "react-router";
import { toast } from "sonner";
import { Download, FileText, RefreshCw, Search, Upload } from "lucide-react";
import { documentDownloadUrl, searchJob, useDocuments, useReindexDocument, useUploadDocument } from "@/api/staff";
import type { DocumentKind, Job, SearchHit, TrustLevel } from "@/api/types";
import { useCan } from "@/app/StaffLayout";
import { EmptyState, ErrorPanel, LoadingRows } from "@/components/states";
import { docStatusTone } from "@/components/tones";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Input, Select } from "@/components/ui/field";
import { Pill } from "@/components/ui/pill";
import { Spinner } from "@/components/ui/spinner";
import { cn } from "@/lib/cn";
import { errorText } from "@/lib/errors";
import { formatBytes, formatRelative } from "@/lib/format";
import { viaOrigin } from "@/lib/storage-url";

const KINDS: DocumentKind[] = ["job_spec", "reference", "rubric_source"];
const MAX = 25 * 1024 * 1024;

export function DocumentsTab() {
  const { t } = useTranslation();
  const { job } = useOutletContext<{ job: Job }>();
  const can = useCan();
  const docs = useDocuments(job.id);
  const upload = useUploadDocument(job.id);
  const reindex = useReindexDocument(job.id);
  const [kind, setKind] = useState<DocumentKind>("job_spec");
  const [trust, setTrust] = useState<TrustLevel>("trusted");
  const [over, setOver] = useState(false);
  const input = useRef<HTMLInputElement>(null);

  function send(file: File | undefined) {
    if (!file) return;
    if (file.size > MAX) {
      toast.error(t("errors.tooLarge"));
      return;
    }
    upload.mutate(
      { file, kind, trust },
      {
        onSuccess: (res) => toast(res.duplicate ? t("documents.duplicate") : t("documents.uploaded")),
        onError: (err) => toast.error(errorText(t, err)),
      },
    );
  }

  function onDrop(e: DragEvent) {
    e.preventDefault();
    setOver(false);
    send(e.dataTransfer.files[0]);
  }

  async function download(id: string) {
    try {
      const { url } = await documentDownloadUrl(id);
      window.location.assign(viaOrigin(url));
    } catch (err) {
      toast.error(errorText(t, err));
    }
  }

  return (
    <div className="grid gap-12 lg:grid-cols-[minmax(0,1fr)_22rem]">
      <div className="flex flex-col gap-6">
        <p className="max-w-2xl text-ink-soft">{t("documents.lead")}</p>

        {can.write && job.status !== "closed" && (
          <div
            onDragOver={(e) => {
              e.preventDefault();
              setOver(true);
            }}
            onDragLeave={() => setOver(false)}
            onDrop={onDrop}
            className={cn(
              "flex flex-wrap items-center gap-4 rounded-panel border border-dashed px-5 py-5 transition-colors",
              over ? "border-rose-deep bg-rose-soft" : "border-line-strong bg-surface",
            )}
          >
            <Upload className="size-5 text-ink-soft" aria-hidden />
            <span className="mr-auto text-ink-soft">{t("documents.drop")}</span>
            <Select aria-label={t("documents.kind")} value={kind} onChange={(e) => setKind(e.target.value as DocumentKind)} className="w-52">
              {KINDS.map((k) => (
                <option key={k} value={k}>
                  {t(`enums.docKind.${k}`)}
                </option>
              ))}
            </Select>
            <Select aria-label={t("documents.trust")} title={t("documents.trustHint")} value={trust} onChange={(e) => setTrust(e.target.value as TrustLevel)} className="w-40">
              <option value="trusted">{t("enums.trust.trusted")}</option>
              <option value="untrusted">{t("enums.trust.untrusted")}</option>
            </Select>
            <input
              ref={input}
              type="file"
              accept=".pdf,.docx,.txt,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document,text/plain"
              className="sr-only"
              onChange={(e) => {
                send(e.target.files?.[0]);
                e.target.value = "";
              }}
            />
            <Button variant="primary" pending={upload.isPending} onClick={() => input.current?.click()}>
              {t("documents.choose")}
            </Button>
          </div>
        )}

        {docs.isPending ? (
          <LoadingRows rows={3} />
        ) : docs.isError ? (
          <ErrorPanel error={docs.error} onRetry={() => void docs.refetch()} />
        ) : docs.data.length === 0 ? (
          <EmptyState>{t("documents.empty")}</EmptyState>
        ) : (
          <ul className="flex flex-col divide-y divide-line border-y border-line">
            {docs.data.map((d) => {
              const busy = !["indexed", "failed"].includes(d.status);
              const mismatch = d.detected_language && d.detected_language !== job.interview_language;
              return (
                <li key={d.id} className="flex flex-wrap items-start gap-4 py-4">
                  <FileText className="mt-0.5 size-5 text-ink-faint" aria-hidden />
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
                      <span className="truncate font-medium">{d.filename}</span>
                      <Pill tone={docStatusTone[d.status]}>
                        {busy && <Spinner className="size-3" />}
                        {t(`enums.docStatus.${d.status}`)}
                      </Pill>
                      {d.trust_level === "untrusted" && <Pill tone="outline">{t("enums.trust.untrusted")}</Pill>}
                    </div>
                    <p className="mt-1 text-sm text-ink-soft tabular">
                      {[
                        t(`enums.docKind.${d.kind}`),
                        formatBytes(d.size_bytes),
                        d.page_count ? t("documents.pages", { count: d.page_count }) : null,
                        formatRelative(d.created_at),
                      ]
                        .filter(Boolean)
                        .join(", ")}
                    </p>
                    {d.error && <p className="mt-1.5 text-sm text-clay-deep">{d.error}</p>}
                    {mismatch && (
                      <p className="mt-1.5 text-sm text-honey-deep">
                        {t("documents.languageMismatch", {
                          doc: d.detected_language ?? "",
                          job: t(`enums.language.${job.interview_language}`),
                        })}
                      </p>
                    )}
                    {d.sanitation_report && (
                      <p className="mt-1.5 text-sm text-ink-faint">
                        {t("documents.sanitation")}: {d.sanitation_report}
                      </p>
                    )}
                  </div>
                  <div className="flex gap-1">
                    <Button size="icon-sm" variant="quiet" onClick={() => void download(d.id)} aria-label={t("documents.download")} title={t("documents.download")}>
                      <Download />
                    </Button>
                    {can.write && (
                      <Button
                        size="icon-sm"
                        variant="quiet"
                        disabled={busy}
                        onClick={() => reindex.mutate(d.id)}
                        aria-label={t("documents.reindex")}
                        title={t("documents.reindex")}
                      >
                        <RefreshCw />
                      </Button>
                    )}
                  </div>
                </li>
              );
            })}
          </ul>
        )}
      </div>

      <SearchProbe jobId={job.id} />
    </div>
  );
}

function SearchProbe({ jobId }: { jobId: string }) {
  const { t } = useTranslation();
  const [query, setQuery] = useState("");
  const [rerank, setRerank] = useState(true);
  const [hits, setHits] = useState<SearchHit[] | null>(null);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<unknown>(null);

  async function run(e: FormEvent) {
    e.preventDefault();
    if (query.trim().length < 2) return;
    setPending(true);
    setError(null);
    try {
      setHits(await searchJob(jobId, query.trim(), rerank));
    } catch (err) {
      setError(err);
    } finally {
      setPending(false);
    }
  }

  return (
    <aside className="flex flex-col gap-4 lg:sticky lg:top-24 lg:self-start">
      <div>
        <h2 className="font-serif text-xl font-medium">{t("documents.searchTitle")}</h2>
        <p className="mt-1.5 text-sm text-ink-soft">{t("documents.searchLead")}</p>
      </div>
      <form onSubmit={run} className="flex flex-col gap-3">
        <div className="flex gap-2">
          <Input value={query} onChange={(e) => setQuery(e.target.value)} placeholder={t("documents.searchPlaceholder")} aria-label={t("documents.search")} />
          <Button type="submit" size="icon" pending={pending} aria-label={t("documents.search")}>
            {!pending && <Search />}
          </Button>
        </div>
        <label className="flex items-center gap-2.5 text-sm text-ink-soft">
          <Checkbox checked={rerank} onCheckedChange={(v) => setRerank(v === true)} />
          {t("documents.rerank")}
        </label>
      </form>
      {error !== null && <ErrorPanel error={error} />}
      {hits && hits.length === 0 && <p className="text-sm text-ink-soft">{t("documents.noHits")}</p>}
      {hits && hits.length > 0 && (
        <ol className="flex flex-col gap-3">
          {hits.slice(0, 6).map((h) => (
            <li key={h.chunk_id} className="rounded-panel bg-surface p-4">
              <p className="line-clamp-5 text-sm leading-relaxed">{h.content}</p>
              <p className="mt-2 text-sm text-ink-faint tabular">
                {[h.section_path, h.page_from ? t("documents.hitMeta", { page: h.page_from }) : null, t(`enums.docKind.${h.kind}`)]
                  .filter(Boolean)
                  .join(", ")}
              </p>
            </li>
          ))}
        </ol>
      )}
    </aside>
  );
}
