import { useTranslation } from "react-i18next";
import { Download } from "lucide-react";
import { toast } from "sonner";
import { documentDownloadUrl } from "@/api/staff";
import type { Application, CvRole } from "@/api/types";
import { Button } from "@/components/ui/button";
import { Tooltip } from "@/components/ui/tooltip";
import { errorText } from "@/lib/errors";
import { percent } from "@/lib/format";
import { viaOrigin } from "@/lib/storage-url";

export function CvProfile({ app }: { app: Application }) {
  const { t } = useTranslation();
  const p = app.cv_profile;
  const skills = Array.isArray(p?.skills) ? p.skills : [];
  const roles = Array.isArray(p?.roles) ? p.roles : [];
  const years = typeof p?.years_experience === "number" ? p.years_experience : typeof p?.total_years === "number" ? (p.total_years as number) : null;

  async function download() {
    if (!app.resume_document_id) return;
    try {
      const { url } = await documentDownloadUrl(app.resume_document_id);
      window.location.assign(viaOrigin(url));
    } catch (err) {
      toast.error(errorText(t, err));
    }
  }

  return (
    <section className="flex flex-col gap-4">
      <div className="flex items-center justify-between gap-3">
        <h2 className="font-serif text-xl font-medium">{t("application.profile")}</h2>
        {app.resume_document_id && (
          <Button size="sm" variant="quiet" onClick={() => void download()}>
            <Download />
            {t("application.downloadCv")}
          </Button>
        )}
      </div>
      {!p ? (
        <p className="text-sm text-ink-faint">{t("application.noProfile")}</p>
      ) : (
        <>
          {typeof p.summary === "string" && <p className="leading-relaxed text-ink-soft">{p.summary}</p>}
          <dl className="grid grid-cols-[auto_1fr] gap-x-5 gap-y-3 text-sm">
            {skills.length > 0 && (
              <>
                <dt className="text-ink-soft">{t("application.skills")}</dt>
                <dd className="flex flex-wrap gap-1.5">
                  {skills.slice(0, 18).map((s) => (
                    <span key={String(s)} className="rounded-full bg-sunken px-2.5 py-0.5">
                      {String(s)}
                    </span>
                  ))}
                </dd>
              </>
            )}
            {roles.length > 0 && (
              <>
                <dt className="text-ink-soft">{t("application.roles")}</dt>
                <dd>
                  <ul className="flex flex-col gap-1">
                    {roles.map((r, i) => (
                      <li key={i}>{roleLabel(r)}</li>
                    ))}
                  </ul>
                </dd>
              </>
            )}
            {years !== null && (
              <>
                <dt className="text-ink-soft">{t("application.experience")}</dt>
                <dd className="tabular">{years}</dd>
              </>
            )}
            {app.cv_match_score !== null && (
              <>
                <dt className="text-ink-soft">{t("application.cvMatch")}</dt>
                <dd>
                  <Tooltip content={t("candidates.cvAdvisory")}>
                    <span className="cursor-help tabular underline decoration-dotted underline-offset-4">{percent(app.cv_match_score)}</span>
                  </Tooltip>
                </dd>
              </>
            )}
          </dl>
        </>
      )}
      {app.probing_topics && app.probing_topics.length > 0 && (
        <div>
          <h3 className="text-sm font-medium">{t("application.probing")}</h3>
          <ul className="mt-2 flex flex-col gap-1.5">
            {app.probing_topics.map((topic, i) => (
              <li key={i} className="border-l-2 border-sky pl-3 text-[0.95rem] text-ink-soft">
                {String(topic)}
              </li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}

/** "Backend Developer · Acme (2021–2024)"; a bare string is shown as is. */
function roleLabel(role: CvRole | string): string {
  if (typeof role === "string") return role;
  const head = [role.title, role.organization].filter(Boolean).join(" · ");
  return role.years ? `${head} (${role.years})` : head;
}
