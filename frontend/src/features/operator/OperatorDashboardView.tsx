/**
 * CSC Operator Dashboard: today's assistance statistics, active sessions list,
 * and "Start New Citizen Assistance" CTA. All numbers come from real backend sessions.
 */
import { CheckCircle2, ClipboardList, Clock, FileCheck2, PlusCircle, Trash2, Users } from "lucide-react";
import { useTranslation } from "react-i18next";

import { Disclaimer } from "@/components/Disclaimer";
import { FormError } from "@/components/FormError";
import { PageHeader } from "@/components/PageHeader";
import { StatCard } from "@/components/StatCard";
import { StatusBadge } from "@/components/StatusBadge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import type { OperatorDashboard, OperatorSession } from "@/features/operator/api";

export function OperatorDashboardView({
  dashboard,
  isLoading,
  error,
  onStartNew,
  onResume,
  onEndSession,
  endingId,
  readOnly = false,
}: {
  dashboard: OperatorDashboard | undefined;
  isLoading: boolean;
  error: unknown;
  onStartNew: () => void;
  onResume: (session: OperatorSession) => void;
  onEndSession: (session: OperatorSession) => void;
  endingId: number | null;
  readOnly?: boolean;
}) {
  const { t } = useTranslation();

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow={t("roles.operator")}
        title={t("operator.dashboard.title")}
        description={t("operator.dashboard.subtitle")}
        actions={
          !readOnly ? (
            <Button onClick={onStartNew} data-testid="start-new-assistance">
              <PlusCircle className="mr-2 h-4 w-4" aria-hidden="true" />
              {t("operator.dashboard.startNew")}
            </Button>
          ) : undefined
        }
      />

      {readOnly && (
        <div role="status" className="rounded-lg border border-border bg-muted/40 p-3 text-sm">
          Administrator oversight view: showing aggregate CSC walk-in session counts only. Citizen assistance sessions are started under an Operator account (e.g. <code>operator@demo.test</code>).
        </div>
      )}

      <Disclaimer />

      {isLoading && <p aria-busy="true">{t("common.loading")}</p>}
      <FormError error={error} />

      {dashboard && (
        <>
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <StatCard
              label={t("operator.dashboard.todayTotal")}
              value={dashboard.today_total}
              hint={t("operator.dashboard.todayTotalHint")}
              icon={Users}
              tone="neutral"
            />
            <StatCard
              label={t("operator.dashboard.todayActive")}
              value={dashboard.today_active}
              hint={t("operator.dashboard.ttlHint", { minutes: dashboard.session_ttl_minutes })}
              icon={Clock}
              tone={dashboard.today_active > 0 ? "warn" : "neutral"}
            />
            <StatCard
              label={t("operator.dashboard.todayCompleted")}
              value={dashboard.today_completed}
              hint={t("operator.dashboard.cleanedHint")}
              icon={CheckCircle2}
              tone="ok"
            />
            <StatCard
              label={t("operator.dashboard.appsPrepared")}
              value={dashboard.applications_prepared}
              hint={t("operator.dashboard.noAutoSubmitHint")}
              icon={ClipboardList}
              tone="neutral"
            />
          </div>

          <Card className="space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-lg font-semibold">{t("operator.dashboard.activeSessions")}</h2>
            </div>

            {dashboard.active_sessions.length === 0 ? (
              <div className="rounded-lg border border-dashed border-border p-6 text-center">
                <p className="text-muted-foreground">{t("operator.dashboard.noActive")}</p>
                <Button className="mt-4" onClick={onStartNew}>
                  <PlusCircle className="mr-2 h-4 w-4" aria-hidden="true" />
                  {t("operator.dashboard.startNew")}
                </Button>
              </div>
            ) : (
              <ul className="divide-y divide-border">
                {dashboard.active_sessions.map((s) => (
                  <li
                    key={s.id}
                    className="flex flex-wrap items-center justify-between gap-3 py-3 first:pt-0 last:pb-0"
                  >
                    <div className="space-y-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="font-mono text-sm font-semibold">{s.assistance_id}</span>
                        <StatusBadge status="ok" label={t("operator.dashboard.activeBadge")} />
                        {s.minutes_remaining <= 10 && (
                          <StatusBadge
                            status="warn"
                            label={t("operator.expiryWarningShort", { minutes: s.minutes_remaining })}
                          />
                        )}
                      </div>
                      <p className="flex flex-wrap items-center gap-3 text-xs text-muted-foreground">
                        <span className="inline-flex items-center gap-1">
                          <FileCheck2 className="h-3.5 w-3.5" aria-hidden="true" />
                          {t("operator.dashboard.docsCount", { count: s.documents_count })}
                        </span>
                        <span>· {t(`languages.${s.language}`, s.language)}</span>
                      </p>
                    </div>
                    {!readOnly && (
                      <div className="flex flex-wrap items-center gap-2">
                        <Button variant="outline" onClick={() => onResume(s)}>
                          {t("operator.dashboard.resume")}
                        </Button>
                        <Button
                          variant="outline"
                          disabled={endingId === s.id}
                          onClick={() => {
                            if (window.confirm(t("operator.endConfirm"))) onEndSession(s);
                          }}
                        >
                          <Trash2 className="mr-1.5 h-3.5 w-3.5" aria-hidden="true" />
                          {t("operator.dashboard.endShort")}
                        </Button>
                      </div>
                    )}
                  </li>
                ))}
              </ul>
            )}
          </Card>
        </>
      )}
    </div>
  );
}
