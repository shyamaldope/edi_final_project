/**
 * Institute Admin Invitation Management:
 * - CSV upload + row-by-row validation preview
 * - Real SMTP bulk sending with live batch progress (75+ students)
 * - Invitation status summary, per-student table, Retry Failed, Resend, and Revoke
 */
import { AlertCircle, Mail, RefreshCw, Send, ShieldCheck, Trash2, Upload, UserCheck, Users } from "lucide-react";
import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";

import { FormError } from "@/components/FormError";
import { StatCard } from "@/components/StatCard";
import { StatusBadge, type Status } from "@/components/StatusBadge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import {
  type InvitePreviewOut,
  type InviteStatusItem,
  useInviteBatch,
  useInvitesList,
  usePreviewInvites,
  useResendInvite,
  useResendPendingInvites,
  useRetryFailedInvites,
  useRevokeInvite,
  useSendInvites,
} from "@/features/institute/api";
import { useQueryClient } from "@tanstack/react-query";

const PREVIEW_BADGE: Record<string, Status> = {
  ready: "ok",
  invalid: "fail",
  duplicate: "warn",
  already_member: "warn",
  already_invited: "warn",
};

const INVITE_BADGE: Record<InviteStatusItem["status"], Status> = {
  accepted: "ok",
  pending: "warn",
  expired: "fail",
  revoked: "fail",
  failed: "fail",
};

const DELIVERY_BADGE: Record<string, Status> = {
  smtp_accepted: "ok",
  sent: "ok",
  simulated: "warn",
  queued: "warn",
  sending: "warn",
  pending: "warn",
  failed: "fail",
};

const CONSENT_BADGE: Record<InviteStatusItem["consent_status"], Status> = {
  granted: "ok",
  pending: "warn",
  not_joined: "warn",
};

function shortDate(iso: string | null): string {
  if (!iso) return "–";
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleDateString();
}

export function InstituteInvitesPanel({ institutionId }: { institutionId: number | null }) {
  const { t } = useTranslation();
  const queryClient = useQueryClient();
  const [preview, setPreview] = useState<InvitePreviewOut | null>(null);
  const [trackedBatchId, setTrackedBatchId] = useState<number | null>(null);
  const previewMut = usePreviewInvites(institutionId);
  const sendMut = useSendInvites(institutionId);
  const listQuery = useInvitesList(institutionId, institutionId !== null);
  const batchQuery = useInviteBatch(trackedBatchId, institutionId);
  const resendOne = useResendInvite(institutionId);
  const resendPending = useResendPendingInvites(institutionId);
  const retryFailed = useRetryFailedInvites(institutionId);
  const revokeOne = useRevokeInvite(institutionId);

  const deliveryMode = listQuery.data?.delivery_mode ?? preview?.delivery_mode ?? "console";
  const smtpConfigured = listQuery.data?.smtp_configured ?? preview?.smtp_configured ?? (deliveryMode === "smtp");
  const smtpError = listQuery.data?.smtp_error ?? preview?.smtp_error ?? null;
  const activeBatch = batchQuery.data ?? listQuery.data?.active_batch ?? null;
  const summary = listQuery.data?.summary;
  const invitations = listQuery.data?.invitations ?? [];

  useEffect(() => {
    if (
      batchQuery.data &&
      batchQuery.data.status !== "queued" &&
      batchQuery.data.status !== "running"
    ) {
      void queryClient.invalidateQueries({ queryKey: ["institute", "invites"] });
    }
  }, [batchQuery.data, queryClient]);

  const readyRows = (preview?.rows ?? [])
    .filter((r) => r.status === "ready")
    .map(({ email, course_stream, course_year, category, district }) => ({
      email,
      course_stream,
      course_year,
      category,
      district,
    }));

  return (
    <div className="space-y-6">
      <Card className="space-y-4">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h2 className="text-lg font-semibold">{t("institute.invitesTitle")}</h2>
            <p className="text-sm text-muted-foreground">{t("institute.invitesHelp")}</p>
          </div>
          <StatusBadge
            status={deliveryMode === "smtp" && smtpConfigured ? "ok" : "warn"}
            label={
              deliveryMode === "smtp" && smtpConfigured
                ? t("institute.invites.modeSmtp", "Real SMTP Active")
                : t("institute.invites.modeConsole", "Email Mode: Console / Unconfigured")
            }
          />
        </div>

        {smtpError && (
          <div role="alert" className="flex items-start gap-2 rounded-lg border border-fail/40 bg-fail/10 p-3 text-sm text-fail">
            <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
            <div>
              <p className="font-medium">SMTP configuration issue</p>
              <p className="text-xs">{smtpError}</p>
            </div>
          </div>
        )}

        <label className="flex cursor-pointer flex-col gap-1.5 rounded-lg border border-dashed border-border p-4 hover:border-primary/60">
          <span className="inline-flex items-center gap-2 text-sm font-medium">
            <Upload className="h-4 w-4" aria-hidden="true" />
            {t("institute.invitesFile")}
          </span>
          <input
            type="file"
            accept=".csv,text/csv"
            onChange={(e) => {
              const file = e.target.files?.[0];
              if (file) {
                sendMut.reset();
                previewMut.mutate(file, { onSuccess: (data) => setPreview(data) });
              }
              e.target.value = "";
            }}
          />
        </label>

        {previewMut.isPending && <p aria-busy="true">{t("common.loading")}</p>}
        <FormError error={previewMut.error ?? sendMut.error} />

        {preview && (
          <div className="space-y-3 rounded-lg border border-border p-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <p className="text-sm font-medium">
                {t("institute.invites.previewSummary", {
                  total: preview.total,
                  ready: preview.ready,
                  invalid: preview.invalid,
                  duplicate: preview.duplicate,
                  existing: preview.already_member + preview.already_invited,
                })}
              </p>
              <div className="flex gap-2">
                <Button variant="outline" onClick={() => setPreview(null)}>
                  {t("institute.invites.clearPreview")}
                </Button>
                <Button
                  disabled={readyRows.length === 0 || sendMut.isPending}
                  onClick={() =>
                    sendMut.mutate(readyRows, {
                      onSuccess: (res) => {
                        setPreview(null);
                        if (res.batch_id) setTrackedBatchId(res.batch_id);
                      },
                    })
                  }
                >
                  <Send className="mr-2 h-4 w-4" aria-hidden="true" />
                  {t("institute.invites.sendButton", { count: readyRows.length })}
                </Button>
              </div>
            </div>

            <div className="max-h-64 overflow-auto">
              <table className="data-table text-sm">
                <thead>
                  <tr className="border-b border-border">
                    <th className="p-2">#</th>
                    <th className="p-2">{t("institute.invites.cols.email")}</th>
                    <th className="p-2">{t("institute.cols.course")}</th>
                    <th className="p-2">{t("institute.cols.category")}</th>
                    <th className="p-2">{t("institute.cols.status")}</th>
                    <th className="p-2">Details</th>
                  </tr>
                </thead>
                <tbody>
                  {preview.rows.map((r) => (
                    <tr key={`${r.row_number}-${r.email}`} className="border-b border-border">
                      <td className="p-2">{r.row_number}</td>
                      <td className="p-2">{r.email || "–"}</td>
                      <td className="p-2">
                        {[r.course_stream, r.course_year ? `Yr ${r.course_year}` : null]
                          .filter(Boolean)
                          .join(" · ") || "–"}
                      </td>
                      <td className="p-2">{r.category ?? "–"}</td>
                      <td className="p-2">
                        <StatusBadge
                          status={PREVIEW_BADGE[r.status] ?? "warn"}
                          label={t(`institute.invites.previewStatus.${r.status}`, r.status)}
                        />
                      </td>
                      <td className="p-2 text-xs text-muted-foreground">{r.reason ?? "Ready"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )}

        {sendMut.data && (
          <div role="status" className="rounded-lg border border-border bg-muted/40 p-3 text-sm">
            <p className="font-medium">
              {sendMut.data.batch_status === "queued" || sendMut.data.batch_status === "running"
                ? `Queued ${sendMut.data.queued ?? sendMut.data.invitations.length} invitation(s) for background ${sendMut.data.delivery_mode.toUpperCase()} delivery (skipped ${sendMut.data.skipped}).`
                : t("institute.invites.sendResult", {
                    sent: sendMut.data.sent,
                    failed: sendMut.data.failed,
                    skipped: sendMut.data.skipped,
                  })}
            </p>
            {sendMut.data.delivery_mode === "console" && (
              <p className="mt-1 text-xs text-muted-foreground">
                {t("institute.invites.simulatedNote")}
              </p>
            )}
          </div>
        )}

        {activeBatch && activeBatch.total > 0 && (
          <div
            data-testid="invite-batch-progress"
            role="status"
            className="space-y-2 rounded-lg border border-border p-3 text-sm"
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="font-medium">
                Batch #{activeBatch.id} ({activeBatch.status.replace(/_/g, " ")})
              </span>
              <span className="text-xs text-muted-foreground">
                SMTP Accepted: {activeBatch.smtp_accepted} · Queued: {activeBatch.queued} · Sending:{" "}
                {activeBatch.sending} · Retrying: {activeBatch.retrying} · Failed: {activeBatch.failed}
              </span>
            </div>
            <div className="h-2 w-full overflow-hidden rounded-full bg-muted">
              <div
                className="h-full bg-primary transition-all"
                style={{
                  width: `${Math.min(
                    100,
                    Math.round(
                      ((activeBatch.smtp_accepted + activeBatch.failed) /
                        Math.max(1, activeBatch.total)) *
                        100,
                    ),
                  )}%`,
                }}
              />
            </div>
            {activeBatch.error && <p className="text-xs text-fail">{activeBatch.error}</p>}
          </div>
        )}
      </Card>

      {summary && (
        <div className="grid gap-4 sm:grid-cols-3 lg:grid-cols-6">
          <StatCard label={t("institute.invites.stats.total")} value={summary.total_invited} icon={Mail} tone="neutral" />
          <StatCard label={t("institute.invites.stats.pending")} value={summary.pending} icon={RefreshCw} tone="warn" />
          <StatCard label={t("institute.invites.stats.joined")} value={summary.joined} icon={Users} tone="ok" />
          <StatCard label={t("institute.invites.stats.consentPending")} value={summary.consent_pending} icon={ShieldCheck} tone="warn" />
          <StatCard label={t("institute.invites.stats.sharing")} value={summary.sharing_data} icon={UserCheck} tone="ok" />
          <StatCard label={t("institute.invites.stats.expiredOrFailed")} value={summary.expired_or_failed} icon={Trash2} tone={summary.expired_or_failed > 0 ? "fail" : "neutral"} />
        </div>
      )}

      <Card className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="text-lg font-semibold">{t("institute.invites.listTitle")}</h3>
          <div className="flex flex-wrap gap-2">
            {(summary?.failed ?? 0) > 0 && (
              <Button
                variant="outline"
                disabled={retryFailed.isPending}
                onClick={() =>
                  retryFailed.mutate(undefined, {
                    onSuccess: (b) => setTrackedBatchId(b.id),
                  })
                }
              >
                <RefreshCw className="mr-2 h-4 w-4" aria-hidden="true" />
                Retry Failed ({summary?.failed ?? 0})
              </Button>
            )}
            <Button
              variant="outline"
              disabled={
                resendPending.isPending ||
                (summary?.pending ?? 0) + (summary?.expired_or_failed ?? 0) === 0
              }
              onClick={() => resendPending.mutate()}
            >
              <RefreshCw className="mr-2 h-4 w-4" aria-hidden="true" />
              {t("institute.invites.resendPending")}
            </Button>
          </div>
        </div>

        {resendPending.data && (
          <p role="status" className="text-sm">
            {t("institute.invites.resendResult", {
              sent: resendPending.data.sent,
              failed: resendPending.data.failed,
            })}
          </p>
        )}

        {listQuery.isLoading && <p aria-busy="true">{t("common.loading")}</p>}

        {listQuery.isError && (
          <div role="alert" className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-fail/40 bg-fail/10 p-3 text-sm text-fail">
            <span>Unable to load invitation tracking. Please retry.</span>
            <Button variant="outline" onClick={() => void listQuery.refetch()}>
              Retry
            </Button>
          </div>
        )}

        <FormError error={resendPending.error ?? retryFailed.error ?? resendOne.error ?? revokeOne.error} />

        {!listQuery.isLoading && !listQuery.isError && invitations.length === 0 ? (
          <p className="text-sm text-muted-foreground">{t("institute.invites.empty")}</p>
        ) : null}

        {invitations.length > 0 && (
          <div className="overflow-x-auto">
            <table className="data-table text-sm">
              <thead>
                <tr className="border-b border-border">
                  <th className="p-2">{t("institute.invites.cols.email")}</th>
                  <th className="p-2">{t("institute.cols.course")}</th>
                  <th className="p-2">{t("institute.invites.cols.inviteStatus")}</th>
                  <th className="p-2">{t("institute.invites.cols.delivery")}</th>
                  <th className="p-2">Created / Expires</th>
                  <th className="p-2">{t("institute.invites.cols.consent")}</th>
                  <th className="p-2">{t("institute.invites.cols.actions")}</th>
                </tr>
              </thead>
              <tbody>
                {invitations.map((inv) => (
                  <tr key={inv.id} className="border-b border-border align-top">
                    <td className="p-2 font-medium">{inv.email}</td>
                    <td className="p-2">
                      {[inv.course_stream, inv.course_year ? `Yr ${inv.course_year}` : null, inv.category]
                        .filter(Boolean)
                        .join(" · ") || "–"}
                    </td>
                    <td className="p-2">
                      <StatusBadge
                        status={INVITE_BADGE[inv.status]}
                        label={t(`institute.invites.status.${inv.status}`, inv.status)}
                      />
                    </td>
                    <td className="p-2">
                      <StatusBadge
                        status={DELIVERY_BADGE[inv.delivery_status] ?? "warn"}
                        label={t(`institute.invites.delivery.${inv.delivery_status}`, inv.delivery_status)}
                      />
                      {inv.delivery_error && (
                        <p className="mt-1 text-xs text-fail">{inv.delivery_error}</p>
                      )}
                    </td>
                    <td className="p-2 text-xs text-muted-foreground">
                      <div>{shortDate(inv.created_at)}</div>
                      <div>Exp: {shortDate(inv.expires_at)}</div>
                    </td>
                    <td className="p-2">
                      <StatusBadge
                        status={CONSENT_BADGE[inv.consent_status]}
                        label={t(`institute.invites.consent.${inv.consent_status}`, inv.consent_status)}
                      />
                    </td>
                    <td className="p-2">
                      {inv.status !== "accepted" && inv.status !== "revoked" && (
                        <div className="flex flex-wrap gap-1.5">
                          <Button
                            variant="outline"
                            disabled={resendOne.isPending}
                            onClick={() => resendOne.mutate(inv.id)}
                          >
                            {t("institute.invites.resend")}
                          </Button>
                          <Button
                            variant="outline"
                            disabled={revokeOne.isPending}
                            onClick={() => {
                              if (window.confirm(t("institute.invites.revokeConfirm", { email: inv.email }))) {
                                revokeOne.mutate(inv.id);
                              }
                            }}
                          >
                            {t("institute.invites.revoke")}
                          </Button>
                        </div>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </div>
  );
}
