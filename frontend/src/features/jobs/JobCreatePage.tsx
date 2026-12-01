import { useTranslation } from "react-i18next";
import { Link, useNavigate } from "react-router";
import { toast } from "sonner";
import { useCreateJob } from "@/api/staff";
import { PageHeader } from "@/components/states";
import { errorText } from "@/lib/errors";
import { JobForm } from "./JobForm";

export function JobCreatePage() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const create = useCreateJob();

  return (
    <div className="flex flex-col gap-8">
      <Link to="/jobs" className="text-sm text-ink-soft hover:text-ink">
        {t("jobs.title")}
      </Link>
      <PageHeader title={t("jobs.create")} />
      <JobForm
        submitLabel={t("jobs.create")}
        pending={create.isPending}
        error={create.error ? errorText(t, create.error) : null}
        onSubmit={(input) =>
          create.mutate(input, {
            onSuccess: (job) => {
              toast(t("jobs.form.created"));
              navigate(`/jobs/${job.id}/rubric`);
            },
          })
        }
      />
    </div>
  );
}
