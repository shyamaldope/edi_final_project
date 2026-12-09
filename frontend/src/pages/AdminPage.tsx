/**
 * Super admin page (SPEC F17, F19): platform analytics (groups < 10 hidden),
 * scheme and ingestion-job counts, "check GR sources for changes" and
 * "run the daily jobs now" (normally done by the scheduler), user and role
 * management, and published scheme versions with rollback.
 */
import {
  type UseMutationResult,
  type UseQueryResult,
  useMutation,
  useQuery,
} from "@tanstack/react-query";
import {
  BookOpen,
  ClipboardCheck,
  Cog,
  PlayCircle,
  RefreshCw,
  Users,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import { useSearchParams } from "react-router-dom";

import { apiFetch } from "@/api/client";
import { FormError } from "@/components/FormError";
import { Button } from "@/components/ui/button";
import { PageHeader } from "@/components/PageHeader";
import { StatCard } from "@/components/StatCard";
import { Card } from "@/components/ui/card";
import { AuditPanel } from "@/features/admin/AuditPanel";
import { CollegesPanel } from "@/features/admin/CollegesPanel";
import { MonitoringPanel } from "@/features/admin/MonitoringPanel";
import { SchemesPanel } from "@/features/admin/SchemesPanel";
import { UsersPanel } from "@/features/admin/UsersPanel";
import { type Analytics, issueLabel } from "@/features/institute/api";
import { cn } from "@/lib/utils";

const TABS = [
  "overview",
  "monitoring",
  "users",
  "colleges",
  "schemes",
  "audit",
] as const;
type Tab = (typeof TABS)[number];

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
    mutationFn: () =>
      apiFetch<ChangeResult[]>("/api/admin/sources/check-changes", {
        method: "POST",
      }),
  });
  const jobs = useMutation({
    mutationFn: () =>
      apiFetch<{
        notifications: Record<string, number>;
        operator_sessions_purged: number;
      }>("/api/admin/jobs/run", {
        method: "POST",
      }),
  });

  const [params, setParams] = useSearchParams();
  const tab = (params.get("tab") as Tab | null) ?? "overview";

  return (
    <div>
      <PageHeader
        eyebrow={t("roles.super_admin")}
        title={t("admin.title")}
        description={t("admin.intro")}
      />
      <div
        role="tablist"
        aria-label={t("admin.title")}
        className="mb-6 flex flex-wrap gap-1 rounded-xl border border-border bg-card p-1"
      >
        {TABS.map((key) => (
          <button
            key={key}
            role="tab"
            type="button"
            aria-selected={tab === key}
            onClick={() => setParams({ tab: key })}
            className={cn(
              "min-h-10 rounded-lg px-4 font-medium",
              tab === key
                ? "bg-primary text-primary-foreground"
                : "hover:bg-muted",
            )}
          >
            {t(`admin.tabs.${key}`)}
          </button>
        ))}
      </div>
      {tab === "monitoring" && <MonitoringPanel />}
      {tab === "users" && <UsersPanel />}
      {tab === "colleges" && <CollegesPanel />}
      {tab === "schemes" && <SchemesPanel />}
      {tab === "audit" && <AuditPanel />}
      {tab === "overview" && (
        <Overview stats={stats} check={check} jobs={jobs} />
      )}
    </div>
  );
}

function Overview({
  stats,
  check,
  jobs,
}: {
  stats: UseQueryResult<PlatformAnalytics>;
  check: UseMutationResult<ChangeResult[], Error, void>;
  jobs: UseMutationResult<
    { notifications: Record<string, number>; operator_sessions_purged: number },
    Error,
    void
  >;
}) {
  const { t } = useTranslation();
  if (stats.isLoading) return <p aria-busy="true">{t("common.loading")}</p>;
  if (stats.error || !stats.data) return <FormError error={stats.error} />;
  const data = stats.data;
  const sum = (o: Record<string, number>) =>
    Object.values(o).reduce((a, b) => a + b, 0);
  const maxPercent = Math.max(
    1,
    ...data.issues.by_document.map((i) => i.percent),
  );

  return (
    <div className="space-y-6">
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <StatCard
          icon={BookOpen}
          label={t("admin.stats.published")}
          value={data.schemes.published ?? 0}
        />
        <StatCard
          icon={ClipboardCheck}
          tone="warn"
          label={t("admin.stats.toReview")}
          value={
            (data.schemes.needs_review ?? 0) + (data.schemes.approved ?? 0)
          }
        />
        <StatCard
          icon={Cog}
          label={t("admin.stats.jobs")}
          value={sum(data.ingestion_jobs)}
          hint={Object.entries(data.ingestion_jobs)
            .map(([k, v]) => `${k.replace(/_/g, " ")} ${v}`)
            .join(" · ")}
        />
        <StatCard
          icon={Users}
          tone="ok"
          label={t("admin.stats.students")}
          value={data.issues.students}
        />
      </div>

      <div className="grid gap-6 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <h2 className="text-lg font-semibold">
            {t("admin.issuesTitle", { count: data.issues.students })}
          </h2>
          <p className="mb-4 text-sm text-muted-foreground">
            {t("institute.minGroup", { n: data.issues.min_group })}
          </p>
          {data.issues.by_document.length === 0 && (
            <p className="text-muted-foreground">{t("admin.noIssues")}</p>
          )}
          <ol className="space-y-3">
            {data.issues.by_document.map((i) => (
              <li key={i.issue}>
                <div className="flex justify-between gap-2 text-sm">
                  <span className="font-medium">{issueLabel(i.issue, t)}</span>
                  <span className="text-muted-foreground">
                    {t("institute.studentsPercent", {
                      count: i.students,
                      percent: i.percent,
                    })}
                  </span>
                </div>
                <div
                  className="mt-1 h-2 rounded-full bg-muted"
                  aria-hidden="true"
                >
                  <div
                    className="h-full rounded-full bg-accent"
                    style={{ width: `${(100 * i.percent) / maxPercent}%` }}
                  />
                </div>
              </li>
            ))}
          </ol>
        </Card>

        <Card className="space-y-3">
          <h2 className="text-lg font-semibold">{t("admin.maintenance")}</h2>
          <p className="text-sm text-muted-foreground">
            {t("admin.maintenanceHelp")}
          </p>
          <div className="flex flex-col gap-2">
            <Button
              variant="outline"
              disabled={check.isPending}
              onClick={() => check.mutate()}
            >
              <RefreshCw aria-hidden="true" className="h-4 w-4" />
              {check.isPending ? t("common.loading") : t("admin.checkChanges")}
            </Button>
            <Button
              variant="outline"
              disabled={jobs.isPending}
              onClick={() => jobs.mutate()}
            >
              <PlayCircle aria-hidden="true" className="h-4 w-4" />
              {jobs.isPending ? t("common.loading") : t("admin.runJobs")}
            </Button>
          </div>
          <FormError error={check.error ?? jobs.error} />
          {check.data && (
            <div role="status" className="rounded-md bg-muted p-3 text-sm">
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
            <p
              role="status"
              className="rounded-md bg-ok-soft p-3 text-sm text-ok"
            >
              {t("admin.jobsDone", {
                emails: Object.values(jobs.data.notifications).reduce(
                  (a, b) => a + b,
                  0,
                ),
                purged: jobs.data.operator_sessions_purged,
              })}
            </p>
          )}
        </Card>
      </div>
    </div>
  );
}
