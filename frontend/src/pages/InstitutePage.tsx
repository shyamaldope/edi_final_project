/**
 * College scholarship cell dashboard (SPEC F14, F17).
 * Counts by readiness, the most common document problems, a filterable student
 * table, CSV export, invite links, a bulk reminder and grouped analytics.
 * Students who did not consent to share show as "not shared" with no details.
 */
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { FormError } from "@/components/FormError";
import { StatusBadge } from "@/components/StatusBadge";
import { Button } from "@/components/ui/button";
import { PageHeader } from "@/components/PageHeader";
import { Card } from "@/components/ui/card";
import {
  type Filters,
  filterQuery,
  issueLabel,
  READINESS_BADGE,
  type ReadinessStatus,
  useAnalytics,
  useDashboard,
  useInstituteStatus,
  useInvites,
  useRefresh,
  useReminders,
  useInstitutions,
  withInstitution,
} from "@/features/institute/api";
import { download } from "@/features/results/api";

const STATUSES: ReadinessStatus[] = [
  "ready",
  "issues",
  "not_started",
  "not_shared",
];
const FILTERS = ["course_stream", "course_year", "category", "status"] as const;
const PAGE = 25;

export function InstitutePage() {
  const { t } = useTranslation();
  const [filters, setFilters] = useState<Filters>({});
  const [shown, setShown] = useState(PAGE);
  const instStatus = useInstituteStatus();
  const statusVal = instStatus.data?.status;
  const blockedByStatus = statusVal === "pending" || statusVal === "rejected";
  const institutions = useInstitutions();
  const [picked, setPicked] = useState<number | null>(null);
  const institutionId = picked ?? institutions.data?.[0]?.id ?? null;
  const ready = !blockedByStatus && institutionId !== null;
  const board = useDashboard(filters, institutionId, ready);
  const stats = useAnalytics(institutionId, ready);
  const reminders = useReminders(institutionId);
  const refresh = useRefresh(institutionId);
  const invites = useInvites(institutionId);

  if (institutions.isLoading || board.isLoading)
    return <p aria-busy="true">{t("common.loading")}</p>;
  if (institutions.error) return <FormError error={institutions.error} />;
  if (blockedByStatus) {
    return (
      <Card className="mx-auto max-w-xl space-y-2 text-center" data-testid={`institute-status-${statusVal}`}>
        <h1 className="text-xl font-semibold">
          {statusVal === "pending"
            ? t("institute.pendingTitle")
            : t("institute.rejectedTitle")}
        </h1>
        <p className="text-muted-foreground">
          {statusVal === "pending"
            ? t("institute.pendingDesc", { name: instStatus.data?.institution_name ?? "" })
            : t("institute.rejectedDesc", { name: instStatus.data?.institution_name ?? "" })}
        </p>
        {instStatus.data?.review_note && (
          <p className="text-sm text-fail">{instStatus.data.review_note}</p>
        )}
      </Card>
    );
  }
  if (!ready) {
    return (
      <Card className="mx-auto max-w-xl text-center">
        <h1 className="text-xl font-semibold">
          {t("institute.noInstitutionTitle")}
        </h1>
        <p className="mt-2 text-muted-foreground">
          {t("institute.noInstitution")}
        </p>
      </Card>
    );
  }
  if (board.error || !board.data) return <FormError error={board.error} />;
  const data = board.data;

  const optionLabel = (key: string, value: string) =>
    key === "status"
      ? t(`institute.status.${value}`)
      : key === "course_stream"
        ? t(`values.course_stream.${value}`, value)
        : value;

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow={data.institution}
        title={t("institute.title")}
        description={t("institute.summary", {
          total: data.total,
          ms: Math.round(data.elapsed_ms),
        })}
        actions={
          (institutions.data?.length ?? 0) > 1 ? (
            <label className="flex items-center gap-2 text-sm">
              {t("institute.pickInstitution")}
              <select
                className="min-h-11 rounded-md border border-border bg-background px-2"
                value={institutionId ?? ""}
                onChange={(e) => {
                  setPicked(Number(e.target.value));
                  setShown(PAGE);
                }}
              >
                {institutions.data?.map((i) => (
                  <option key={i.id} value={i.id}>
                    {i.name}
                  </option>
                ))}
              </select>
            </label>
          ) : undefined
        }
      />
      <ul
        className="grid grid-cols-2 gap-4 lg:grid-cols-4"
        aria-label={t("institute.countsLabel")}
      >
        {STATUSES.map((s) => (
          <li
            key={s}
            className="rounded-xl border border-border bg-card p-4 shadow-[0_1px_2px_rgba(16,24,40,0.05)]"
          >
            <p className="text-3xl font-bold" data-testid={`count-${s}`}>
              {data.counts[s] ?? 0}
            </p>
            <div className="mt-2">
              <StatusBadge
                status={READINESS_BADGE[s]}
                label={t(`institute.status.${s}`)}
              />
            </div>
            <div
              className="mt-3 h-1.5 rounded-full bg-muted"
              aria-hidden="true"
            >
              <div
                className="h-full rounded-full bg-primary"
                style={{
                  width: `${data.total ? (100 * (data.counts[s] ?? 0)) / data.total : 0}%`,
                }}
              />
            </div>
          </li>
        ))}
      </ul>
      <p className="text-sm text-muted-foreground">
        {t("institute.privacyNote")}
      </p>

      <Card>
        <h2 className="mb-3 text-lg font-semibold">
          {t("institute.topIssues")}
        </h2>
        {data.top_issues.length === 0 ? (
          <p>{t("institute.noIssues")}</p>
        ) : (
          <ol className="space-y-2">
            {data.top_issues.map((issue) => (
              <li key={issue.issue}>
                <div className="flex justify-between gap-2">
                  <span>{issueLabel(issue.issue, t)}</span>
                  <span className="font-medium">
                    {t("institute.studentsPercent", {
                      count: issue.students,
                      percent: issue.percent,
                    })}
                  </span>
                </div>
                <div
                  className="mt-1 h-2 rounded-full bg-muted"
                  aria-hidden="true"
                >
                  <div
                    className="h-full rounded-full bg-warn"
                    style={{ width: `${Math.min(issue.percent, 100)}%` }}
                  />
                </div>
              </li>
            ))}
          </ol>
        )}
      </Card>

      <Card className="space-y-4">
        <h2 className="text-lg font-semibold">{t("institute.students")}</h2>
        <div className="flex flex-wrap gap-3">
          {FILTERS.map((key) => (
            <label key={key} className="flex flex-col text-sm">
              {t(`institute.filters.${key}`)}
              <select
                className="min-h-11 rounded-md border border-border bg-background px-2"
                value={filters[key] ?? ""}
                onChange={(e) => {
                  setFilters({
                    ...filters,
                    [key]: e.target.value || undefined,
                  });
                  setShown(PAGE);
                }}
              >
                <option value="">{t("institute.filters.all")}</option>
                {(key === "status" ? STATUSES : (data.filters[key] ?? [])).map(
                  (v) => (
                    <option key={v} value={v}>
                      {optionLabel(key, v)}
                    </option>
                  ),
                )}
              </select>
            </label>
          ))}
        </div>
        <div className="flex flex-wrap gap-2">
          <Button
            variant="outline"
            onClick={() =>
              void download(
                withInstitution(
                  `/api/institute/export.csv${filterQuery(filters)}`,
                  institutionId,
                ),
                "readiness.csv",
              )
            }
          >
            {t("institute.exportCsv")}
          </Button>
          <Button
            variant="outline"
            disabled={refresh.isPending}
            onClick={() => refresh.mutate()}
          >
            {t("institute.refresh")}
          </Button>
          <Button
            disabled={reminders.isPending}
            onClick={() => {
              if (window.confirm(t("institute.remindConfirm")))
                reminders.mutate("issues");
            }}
          >
            {t("institute.remind")}
          </Button>
        </div>
        {refresh.data && (
          <p role="status">
            {t("institute.refreshed", { count: refresh.data.refreshed })}
          </p>
        )}
        {reminders.data && (
          <p role="status">{t("institute.reminded", reminders.data)}</p>
        )}
        <FormError error={reminders.error ?? refresh.error} />

        <div className="overflow-x-auto">
          <table className="data-table">
            <caption className="sr-only">{t("institute.students")}</caption>
            <thead>
              <tr className="border-b border-border">
                <th className="p-2">{t("institute.cols.name")}</th>
                <th className="p-2">{t("institute.cols.course")}</th>
                <th className="p-2">{t("institute.cols.category")}</th>
                <th className="p-2">{t("institute.cols.status")}</th>
                <th className="p-2">{t("institute.cols.eligible")}</th>
                <th className="p-2">{t("institute.cols.issues")}</th>
              </tr>
            </thead>
            <tbody>
              {data.rows.slice(0, shown).map((row) => (
                <tr
                  key={row.user_id}
                  className="border-b border-border align-top"
                >
                  <td className="p-2">
                    {row.name}
                    <br />
                    <span className="text-muted-foreground">{row.email}</span>
                  </td>
                  <td className="p-2">
                    {row.course_stream
                      ? t(
                          `values.course_stream.${row.course_stream}`,
                          row.course_stream,
                        )
                      : "–"}
                    {row.course_year
                      ? ` · ${t("institute.year", { year: row.course_year })}`
                      : ""}
                  </td>
                  <td className="p-2">{row.category ?? "–"}</td>
                  <td className="p-2">
                    <StatusBadge
                      status={READINESS_BADGE[row.status]}
                      label={t(`institute.status.${row.status}`)}
                    />
                  </td>
                  <td className="p-2">
                    {row.status === "not_shared" ? "–" : row.eligible}
                  </td>
                  <td className="p-2">
                    <ul>
                      {row.issues.map((issue) => (
                        <li key={issue}>{issueLabel(issue, t)}</li>
                      ))}
                    </ul>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {shown < data.rows.length && (
          <Button variant="outline" onClick={() => setShown(shown + PAGE)}>
            {t("institute.showMore", { shown, total: data.rows.length })}
          </Button>
        )}
      </Card>

      {stats.data && (
        <Card className="space-y-4">
          <h2 className="text-lg font-semibold">{t("institute.analytics")}</h2>
          <p className="text-sm text-muted-foreground">
            {t("institute.minGroup", { n: stats.data.min_group })}
          </p>
          <div className="grid gap-6 md:grid-cols-2">
            {(["by_district", "by_category"] as const).map((key) => (
              <table key={key} className="w-full text-left text-sm">
                <caption className="mb-1 text-left font-medium">
                  {t(`institute.${key}`)}
                </caption>
                <thead>
                  <tr className="border-b border-border">
                    <th className="p-1">{t("institute.group")}</th>
                    <th className="p-1">{t("institute.cols.students")}</th>
                    <th className="p-1">{t("institute.withIssue")}</th>
                  </tr>
                </thead>
                <tbody>
                  {stats.data[key].map((g) => (
                    <tr key={g.group} className="border-b border-border">
                      <td className="p-1">
                        {g.group === "other (small groups)"
                          ? t("institute.smallGroups")
                          : g.group}
                      </td>
                      <td className="p-1">{g.students}</td>
                      <td className="p-1">
                        {g.with_issue ?? t("institute.hidden")}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            ))}
          </div>
        </Card>
      )}

      <Card className="space-y-3">
        <h2 className="text-lg font-semibold">{t("institute.invitesTitle")}</h2>
        <p className="text-sm text-muted-foreground">
          {t("institute.invitesHelp")}
        </p>
        <label className="flex flex-col gap-1">
          {t("institute.invitesFile")}
          <input
            type="file"
            accept=".csv,text/csv"
            onChange={(e) => {
              const file = e.target.files?.[0];
              if (file) invites.mutate(file);
            }}
          />
        </label>
        <FormError error={invites.error} />
        {invites.data && (
          <div role="status">
            <p>{t("institute.invitesDone", { count: invites.data.length })}</p>
            <ul className="mt-2 space-y-1 break-all text-sm">
              {invites.data.map((i) => (
                <li key={i.link}>
                  {i.email}: <code>{i.link}</code>
                </li>
              ))}
            </ul>
          </div>
        )}
      </Card>
    </div>
  );
}
