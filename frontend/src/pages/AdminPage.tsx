/**
 * Super admin page (SPEC F17, F19):
 * - Tabs: Overview, Users & roles, Colleges, Schemes & versions
 *   (Source monitoring & Scheme audit tabs removed per user request; backend endpoints preserved).
 * - Overview: 4 interactive clickable cards with accurate DB counts (no Maintenance box),
 *   plus interactive document problem breakdown.
 */
import { useQuery } from "@tanstack/react-query";
import { BookOpen, ClipboardCheck, Cog, Users } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { useNavigate, useSearchParams } from "react-router-dom";

import { apiFetch } from "@/api/client";
import { FormError } from "@/components/FormError";
import { PageHeader } from "@/components/PageHeader";
import { StatCard } from "@/components/StatCard";
import { Card } from "@/components/ui/card";
import { CollegesPanel } from "@/features/admin/CollegesPanel";
import { SchemesPanel } from "@/features/admin/SchemesPanel";
import { UsersPanel } from "@/features/admin/UsersPanel";
import { type Analytics, issueLabel } from "@/features/institute/api";
import { cn } from "@/lib/utils";

const TABS = ["overview", "users", "colleges", "schemes"] as const;
type Tab = (typeof TABS)[number];

interface PlatformAnalytics {
  issues: Analytics;
  schemes: Record<string, number>;
  ingestion_jobs: Record<string, number>;
  real_published?: number;
  synthetic_published?: number;
  open_review_tasks?: number;
  real_students?: number;
  synthetic_students?: number;
}

export function AdminPage() {
  const { t } = useTranslation();
  const stats = useQuery({
    queryKey: ["admin", "analytics"],
    queryFn: () => apiFetch<PlatformAnalytics>("/api/admin/analytics"),
  });

  const [params, setParams] = useSearchParams();
  const rawTab = params.get("tab") as Tab | null;
  const tab: Tab = rawTab && (TABS as readonly string[]).includes(rawTab) ? rawTab : "overview";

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
              tab === key ? "bg-primary text-primary-foreground" : "hover:bg-muted",
            )}
          >
            {t(`admin.tabs.${key}`)}
          </button>
        ))}
      </div>
      {tab === "users" && <UsersPanel />}
      {tab === "colleges" && <CollegesPanel />}
      {tab === "schemes" && <SchemesPanel />}
      {tab === "overview" && (
        <Overview
          stats={stats}
          onOpenTab={(next) => setParams({ tab: next })}
        />
      )}
    </div>
  );
}

function Overview({
  stats,
  onOpenTab,
}: {
  stats: ReturnType<typeof useQuery<PlatformAnalytics>>;
  onOpenTab: (tab: Tab) => void;
}) {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const [selectedIssue, setSelectedIssue] = useState<string | null>(null);

  if (stats.isLoading) return <p aria-busy="true">{t("common.loading")}</p>;
  if (stats.error || !stats.data) return <FormError error={stats.error} />;
  const data = stats.data;
  const sum = (o: Record<string, number>) =>
    Object.values(o).reduce((a, b) => a + b, 0);
  const maxPercent = Math.max(
    1,
    ...data.issues.by_document.map((i) => i.percent),
  );

  const publishedReal = data.real_published ?? data.schemes.published ?? 0;
  const publishedSyn = data.synthetic_published ?? 0;
  const openDrafts =
    data.open_review_tasks ??
    (data.schemes.needs_review ?? 0) + (data.schemes.approved ?? 0);

  return (
    <div className="space-y-6">
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <button
          type="button"
          onClick={() => onOpenTab("schemes")}
          className="text-left transition hover:opacity-90"
        >
          <StatCard
            icon={BookOpen}
            label={t("admin.stats.published")}
            value={publishedReal}
            hint={
              publishedSyn > 0
                ? `${publishedReal} real · +${publishedSyn} test`
                : "Click to manage published schemes"
            }
          />
        </button>

        <button
          type="button"
          onClick={() => navigate("/admin/review")}
          className="text-left transition hover:opacity-90"
        >
          <StatCard
            icon={ClipboardCheck}
            tone="warn"
            label={t("admin.stats.toReview")}
            value={openDrafts}
            hint="Click to open rule review queue"
          />
        </button>

        <button
          type="button"
          onClick={() => navigate("/admin/review")}
          className="text-left transition hover:opacity-90"
        >
          <StatCard
            icon={Cog}
            label={t("admin.stats.jobs")}
            value={sum(data.ingestion_jobs)}
            hint={Object.entries(data.ingestion_jobs)
              .map(([k, v]) => `${k.replace(/_/g, " ")} ${v}`)
              .join(" · ")}
          />
        </button>

        <a
          href="#common-problems-card"
          className="block text-left transition hover:opacity-90"
        >
          <StatCard
            icon={Users}
            tone="ok"
            label={t("admin.stats.students")}
            value={data.issues.students}
            hint={
              data.synthetic_students
                ? `${data.real_students ?? 0} real · ${data.synthetic_students} demo`
                : "Click to view document issues"
            }
          />
        </a>
      </div>

      <Card id="common-problems-card">
        <h2 className="text-lg font-semibold">
          {t("admin.issuesTitle", { count: data.issues.students })}
        </h2>
        <p className="mb-4 text-sm text-muted-foreground">
          {t("institute.minGroup", { n: data.issues.min_group })} Click any row to inspect details.
        </p>
        {data.issues.by_document.length === 0 && (
          <p className="text-muted-foreground">{t("admin.noIssues")}</p>
        )}
        <ol className="space-y-3">
          {data.issues.by_document.map((i) => {
            const isSelected = selectedIssue === i.issue;
            return (
              <li key={i.issue}>
                <button
                  type="button"
                  onClick={() => setSelectedIssue(isSelected ? null : i.issue)}
                  className="w-full rounded-lg p-1.5 text-left transition hover:bg-muted/50"
                >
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
                  {isSelected && (
                    <p className="mt-2 rounded bg-muted/60 p-2 text-xs text-muted-foreground">
                      {i.students} student(s) ({i.percent}%) currently have{" "}
                      <strong>{issueLabel(i.issue, t)}</strong> flagged in their readiness snapshot.
                    </p>
                  )}
                </button>
              </li>
            );
          })}
        </ol>
      </Card>
    </div>
  );
}
