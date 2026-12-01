import { useEffect } from "react";
import { useTranslation } from "react-i18next";
import { isRouteErrorResponse, Link, useRouteError } from "react-router";
import { errorText } from "@/lib/errors";
import { isStaleBuildError, reloadForNewBuild } from "@/lib/stale-build";

export function RouteError() {
  const { t } = useTranslation();
  const error = useRouteError();
  const missing = !error || (isRouteErrorResponse(error) && error.status === 404);
  const stale = isStaleBuildError(error);
  useEffect(() => {
    if (stale) reloadForNewBuild(); // the site was updated while this tab was open
  }, [stale]);
  return (
    <main className="mx-auto max-w-xl px-6 py-24">
      <h1 className="font-serif text-3xl font-medium">{t("errors.pageTitle")}</h1>
      <p className="mt-3 text-ink-soft">{missing ? t("errors.pageMissing") : stale ? t("errors.newVersion") : errorText(t, error)}</p>
      {stale && (
        <button type="button" onClick={() => window.location.reload()} className="mt-6 text-rose-deep underline underline-offset-4">
          {t("errors.reload")}
        </button>
      )}
      <Link to="/jobs" className="mt-8 inline-block text-rose-deep underline-offset-4 hover:underline">
        {t("errors.toJobs")}
      </Link>
    </main>
  );
}
