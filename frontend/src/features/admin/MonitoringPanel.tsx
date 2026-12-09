/**
 * Admin "Source monitoring" (GET/POST /api/admin/monitoring/*): last scan, sources,
 * new schemes detected, changed sources, pending extraction/review, published updates,
 * failed and overdue manual checks, the scheme inventory, open items to act on, and an
 * upload for manual sources (MahaDBT/myScheme/DigiLocker are never fetched by the app).
 * A detected change becomes a review task; nothing is published from here.
 */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  CalendarClock,
  CheckCircle2,
  ClipboardCheck,
  Cpu,
  FilePlus2,
  GitCompare,
  Globe,
  Hand,
  RefreshCw,
  Upload,
} from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { apiFetch } from "@/api/client";
import { FormError } from "@/components/FormError";
import { StatCard } from "@/components/StatCard";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { shortDate } from "@/features/applications/api";

interface Scan {
  id: number;
  trigger: string;
  started_at: string;
  finished_at: string | null;
  checked: number;
  changed: number;
  new_items: number;
  errors: number;
  manual_due: number;
}
interface Dashboard {
  last_scan: Scan | null;
  sources_total: number;
  sources_automatic: number;
  sources_manual: number;
  new_detected: number;
  changed: number;
  pending_extractions: number;
  pending_validation: number;
  published_updates_30d: number;
  failed: number;
  manual_due: number;
  coverage: Record<string, number>;
  recent_scans: Scan[];
}
interface SourceEvent {
  id: number;
  source_id: number;
  source_name: string;
  source_url: string;
  kind: string;
  title: string;
  ingestion_job_id: number | null;
  created_at: string;
}
interface Source {
  id: number;
  key: string;
  name: string;
  url: string;
  portal: string | null;
  kind: string;
  policy: "automatic" | "manual";
  policy_reason: string | null;
  last_checked_at: string | null;
  open_events: number;
}

const BASE = "/api/admin/monitoring";

function EventRow({
  event,
  source,
}: {
  event: SourceEvent;
  source: Source | undefined;
}) {
  const { t } = useTranslation();
  const queryClient = useQueryClient();
  const [resolution, setResolution] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const refresh = () =>
    queryClient.invalidateQueries({ queryKey: ["monitoring"] });
  const resolve = useMutation({
    mutationFn: () =>
      apiFetch(`${BASE}/events/${event.id}/resolve`, {
        method: "POST",
        body: JSON.stringify({ resolution }),
      }),
    onSuccess: refresh,
  });
  const upload = useMutation({
    mutationFn: () => {
      const body = new FormData();
      if (file) body.append("file", file);
      return apiFetch(`${BASE}/sources/${event.source_id}/upload`, {
        method: "POST",
        body,
      });
    },
    onSuccess: refresh,
  });
  return (
    <li className="space-y-2 py-3">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <span>
          <span className="mr-2 rounded-full bg-muted px-2 py-0.5 text-xs font-semibold">
            {t(`monitoring.eventKind.${event.kind}`, event.kind)}
          </span>
          <a
            href={event.source_url}
            target="_blank"
            rel="noreferrer"
            className="font-medium text-primary underline"
          >
            {event.source_name}
          </a>
        </span>
        <span className="text-xs text-muted-foreground">
          {shortDate(event.created_at)}
        </span>
      </div>
      {event.kind === "new_item" && <p className="text-sm">{event.title}</p>}
      {event.ingestion_job_id && (
        <p className="text-sm text-muted-foreground">
          {t("monitoring.reviewQueue", { id: event.ingestion_job_id })}
        </p>
      )}
      {source?.policy_reason && (
        <p className="text-xs text-muted-foreground">{source.policy_reason}</p>
      )}
      <div className="flex flex-wrap items-end gap-2">
        {event.kind === "manual_check_due" && (
          <form
            className="flex flex-wrap items-end gap-2"
            onSubmit={(e) => {
              e.preventDefault();
              upload.mutate();
            }}
          >
            <label className="text-sm">
              <span className="sr-only">{t("monitoring.upload")}</span>
              <input
                type="file"
                accept=".pdf,.html,.htm,.txt"
                className="block min-h-11 text-sm"
                onChange={(e) => setFile(e.target.files?.[0] ?? null)}
              />
            </label>
            <Button
              type="submit"
              variant="outline"
              disabled={!file || upload.isPending}
            >
              <Upload aria-hidden="true" className="mr-1 h-4 w-4" />
              {t("monitoring.upload")}
            </Button>
          </form>
        )}
        <form
          className="flex flex-wrap items-end gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            resolve.mutate();
          }}
        >
          <label className="text-sm">
            <span className="sr-only">{t("monitoring.resolution")}</span>
            <Input
              placeholder={t("monitoring.resolution")}
              value={resolution}
              onChange={(e) => setResolution(e.target.value)}
              maxLength={300}
            />
          </label>
          <Button
            type="submit"
            variant="outline"
            disabled={resolution.trim().length < 3 || resolve.isPending}
          >
            {t("monitoring.resolve")}
          </Button>
        </form>
      </div>
      <FormError error={resolve.error ?? upload.error} />
    </li>
  );
}

export function MonitoringPanel() {
  const { t } = useTranslation();
  const queryClient = useQueryClient();
  const dash = useQuery({
    queryKey: ["monitoring", "dashboard"],
    queryFn: () => apiFetch<Dashboard>(BASE),
  });
  const events = useQuery({
    queryKey: ["monitoring", "events"],
    queryFn: () => apiFetch<SourceEvent[]>(`${BASE}/events`),
  });
  const sources = useQuery({
    queryKey: ["monitoring", "sources"],
    queryFn: () => apiFetch<Source[]>(`${BASE}/sources`),
  });
  const scan = useMutation({
    mutationFn: () => apiFetch<Scan>(`${BASE}/scan`, { method: "POST" }),
    onSuccess: () =>
      queryClient.invalidateQueries({ queryKey: ["monitoring"] }),
  });
  const [showAll, setShowAll] = useState(false);

  if (dash.isLoading) return <p aria-busy="true">{t("common.loading")}</p>;
  if (!dash.data) return <FormError error={dash.error} />;
  const d = dash.data;
  const byId = Object.fromEntries((sources.data ?? []).map((s) => [s.id, s]));
  const openEvents = events.data ?? [];
  const visible = showAll ? openEvents : openEvents.slice(0, 15);

  return (
    <div className="space-y-6">
      <Card className="flex flex-wrap items-center justify-between gap-3">
        <p className="max-w-3xl text-sm text-muted-foreground">
          {t("monitoring.intro")}
        </p>
        <Button
          type="button"
          onClick={() => scan.mutate()}
          disabled={scan.isPending}
        >
          <RefreshCw aria-hidden="true" className="mr-1 h-4 w-4" />
          {t("monitoring.scanNow")}
        </Button>
      </Card>
      <FormError error={scan.error} />
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <StatCard
          icon={CalendarClock}
          label={t("monitoring.lastScan")}
          value={
            d.last_scan
              ? shortDate(d.last_scan.started_at)
              : t("monitoring.never")
          }
        />
        <StatCard
          icon={Globe}
          label={t("monitoring.sources")}
          value={d.sources_total}
          hint={t("monitoring.split", {
            auto: d.sources_automatic,
            manual: d.sources_manual,
          })}
        />
        <StatCard
          icon={FilePlus2}
          tone={d.new_detected ? "warn" : "neutral"}
          label={t("monitoring.newSchemes")}
          value={d.new_detected}
        />
        <StatCard
          icon={GitCompare}
          tone={d.changed ? "warn" : "neutral"}
          label={t("monitoring.changed")}
          value={d.changed}
        />
        <StatCard
          icon={Cpu}
          label={t("monitoring.pendingExtraction")}
          value={d.pending_extractions}
        />
        <StatCard
          icon={ClipboardCheck}
          label={t("monitoring.pendingValidation")}
          value={d.pending_validation}
        />
        <StatCard
          icon={CheckCircle2}
          tone="ok"
          label={t("monitoring.published")}
          value={d.published_updates_30d}
        />
        <StatCard
          icon={AlertTriangle}
          tone={d.failed ? "fail" : "neutral"}
          label={t("monitoring.failed")}
          value={d.failed}
        />
        <StatCard
          icon={Hand}
          tone={d.manual_due ? "warn" : "neutral"}
          label={t("monitoring.manualDue")}
          value={d.manual_due}
        />
      </div>

      <Card>
        <h2 className="mb-3 text-lg font-semibold">
          {t("monitoring.coverage")}
        </h2>
        <ul className="flex flex-wrap gap-3 text-sm">
          {Object.entries(d.coverage).map(([status, count]) => (
            <li
              key={status}
              className="rounded-lg border border-border px-3 py-2"
            >
              <span className="font-semibold">{count}</span>{" "}
              {t(`monitoring.coverageStatus.${status}`, status)}
            </li>
          ))}
        </ul>
      </Card>

      <Card>
        <h2 className="text-lg font-semibold">
          {t("monitoring.events")} ({openEvents.length})
        </h2>
        {openEvents.length === 0 ? (
          <p className="mt-2 text-muted-foreground">
            {t("monitoring.noEvents")}
          </p>
        ) : (
          <ul className="divide-y divide-border">
            {visible.map((e) => (
              <EventRow key={e.id} event={e} source={byId[e.source_id]} />
            ))}
          </ul>
        )}
        {openEvents.length > 15 && (
          <Button
            type="button"
            variant="outline"
            className="mt-3"
            onClick={() => setShowAll(!showAll)}
          >
            {showAll ? t("common.close") : `+${openEvents.length - 15}`}
          </Button>
        )}
      </Card>

      <Card>
        <h2 className="mb-3 text-lg font-semibold">
          {t("monitoring.sourcesTitle")}
        </h2>
        <div className="max-h-96 overflow-auto">
          <table className="w-full text-left text-sm">
            <thead className="sticky top-0 bg-card">
              <tr>
                <th scope="col" className="p-2">
                  {t("monitoring.sourcesTitle")}
                </th>
                <th scope="col" className="p-2">
                  {t("monitoring.policy.manual")}/
                  {t("monitoring.policy.automatic")}
                </th>
                <th scope="col" className="p-2">
                  {t("monitoring.lastChecked")}
                </th>
              </tr>
            </thead>
            <tbody>
              {(sources.data ?? []).map((s) => (
                <tr key={s.id} className="border-t border-border">
                  <td className="p-2">
                    <a
                      href={s.url}
                      target="_blank"
                      rel="noreferrer"
                      className="text-primary underline"
                    >
                      {s.name}
                    </a>
                    <span className="block text-xs text-muted-foreground">
                      {s.portal} · {s.kind}
                    </span>
                  </td>
                  <td className="p-2">{t(`monitoring.policy.${s.policy}`)}</td>
                  <td className="p-2">
                    {s.last_checked_at
                      ? shortDate(s.last_checked_at)
                      : t("monitoring.never")}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
    </div>
  );
}
