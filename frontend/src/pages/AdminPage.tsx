/**
 * Super admin page (SPEC F17, F19): platform analytics (groups < 10 hidden),
 * scheme and ingestion-job counts, "check GR sources for changes" and
 * "run the daily jobs now" (normally done by the scheduler).
 */
import { useMutation, useQuery } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";

import { apiFetch } from "@/api/client";
import { FormError } from "@/components/FormError";
import { Button } from "@/components/ui/button";
import { Card, CardTitle } from "@/components/ui/card";
import { type Analytics, issueLabel } from "@/features/institute/api";

interface PlatformAnalytics {
  issues: Analytics;
  schemes: Record<string, number>;
  ingestion_jobs: Record<string, number>;
}

interface ChangeResult {
  doc_id: string;
  url: string;
  status: "unchanged" | "changed" | "error";
  detail: string | null;
  job_id: number | null;
}

export function AdminPage() {
  const { t } = useTranslation();
  const stats = useQuery({
    queryKey: ["admin", "analytics"],
    queryFn: () => apiFetch<PlatformAnalytics>("/api/admin/analytics"),
  });
  const check = useMutation({
    mutationFn: () => apiFetch<ChangeResult[]>("/api/admin/sources/check-changes", { method: "POST" }),
  });
  const jobs = useMutation({
    mutationFn: () =>
      apiFetch<{ notifications: Record<string, number>; operator_sessions_purged: number }>("/api/admin/jobs/run", {
        method: "POST",
      }),
  });

  if (stats.isLoading) return <p aria-busy="true">{t("common.loading")}</p>;
  if (stats.error || !stats.data) return <FormError error={stats.error} />;
  const data = stats.data;

  return (
    <div className="space-y-6">
      <Card>
        <CardTitle>{t("admin.title")}</CardTitle>
        <div className="grid gap-6 md:grid-cols-2">
          {(["schemes", "ingestion_jobs"] as const).map((key) => (
            <section key={key}>
              <h2 className="mb-2 font-semibold">{t(`admin.${key}`)}</h2>
              <ul>
                {Object.entries(data[key]).map(([status, n]) => (
                  <li key={status}>
                    {status.replace(/_/g, " ")}: <strong>{n}</strong>
                  </li>
                ))}
              </ul>
            </section>
          ))}
        </div>
      </Card>

      <Card>
        <h2 className="mb-2 text-lg font-semibold">{t("admin.issuesTitle", { count: data.issues.students })}</h2>
        <p className="mb-2 text-sm text-muted-foreground">{t("institute.minGroup", { n: data.issues.min_group })}</p>
        <ol className="list-decimal space-y-1 pl-6">
          {data.issues.by_document.map((i) => (
            <li key={i.issue}>
              {issueLabel(i.issue, t)}: {t("institute.studentsPercent", { count: i.students, percent: i.percent })}
            </li>
          ))}
        </ol>
      </Card>

      <Card className="space-y-3">
        <h2 className="text-lg font-semibold">{t("admin.maintenance")}</h2>
        <div className="flex flex-wrap gap-2">
          <Button variant="outline" disabled={check.isPending} onClick={() => check.mutate()}>
            {t("admin.checkChanges")}
          </Button>
          <Button variant="outline" disabled={jobs.isPending} onClick={() => jobs.mutate()}>
            {t("admin.runJobs")}
          </Button>
        </div>
        <FormError error={check.error ?? jobs.error} />
        {check.data && (
          <div role="status">
            {check.data.length === 0 ? (
              <p>{t("admin.noUrlSources")}</p>
            ) : (
              <ul>
                {check.data.map((r) => (
                  <li key={r.doc_id}>
                    {r.doc_id}: {t(`admin.change.${r.status}`)}
                  </li>
                ))}
              </ul>
            )}
          </div>
        )}
        {jobs.data && (
          <p role="status">
            {t("admin.jobsDone", {
              emails: Object.values(jobs.data.notifications).reduce((a, b) => a + b, 0),
              purged: jobs.data.operator_sessions_purged,
            })}
          </p>
        )}
      </Card>
    </div>
  );
}
