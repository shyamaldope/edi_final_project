/**
 * Reviewer home (SPEC F15): upload a GR, then see the review queue.
 * Every uploaded GR becomes a draft that waits here for a human decision.
 */
import { type FormEvent, useState } from "react";
import { useTranslation } from "react-i18next";
import { AlertOctagon, CheckCircle2, Inbox } from "lucide-react";
import { Link } from "react-router-dom";

import { FormError } from "@/components/FormError";
import { StatusBadge, type Status } from "@/components/StatusBadge";
import { Button } from "@/components/ui/button";
import { PageHeader } from "@/components/PageHeader";
import { StatCard } from "@/components/StatCard";
import { Card } from "@/components/ui/card";
import { Input, Label } from "@/components/ui/input";
import { type TaskSummary, useBulkUploadGrs, useTasks, useUploadGr } from "@/features/review/api";

function taskStatus(task: TaskSummary): Status {
  if (task.status === "published") return "ok";
  if (task.status === "rejected" || task.errors > 0) return "fail";
  return "warn";
}

function UploadForm() {
  const { t } = useTranslation();
  const upload = useUploadGr();
  const bulkUpload = useBulkUploadGrs();
  const [files, setFiles] = useState<File[]>([]);
  const [validationError, setValidationError] = useState<string | null>(null);

  const firstFile = files[0];
  const isBulk =
    files.length > 1 || (firstFile ? firstFile.name.toLowerCase().endsWith(".zip") : false);

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setValidationError(null);
    if (!firstFile) {
      setValidationError(t("validation.required", "Please select a GR file to upload."));
      return;
    }
    const maxBytes = 20 * 1024 * 1024;
    for (const f of files) {
      const lower = f.name.toLowerCase();
      if (!lower.endsWith(".pdf") && !lower.endsWith(".txt") && !lower.endsWith(".zip")) {
        setValidationError("Only PDF, TXT, or ZIP files are supported.");
        return;
      }
      if (f.size > maxBytes) {
        setValidationError(`File "${f.name}" exceeds the 20 MB size limit.`);
        return;
      }
    }
    const raw = new FormData(event.currentTarget);
    const schemeId = String(raw.get("scheme_id") ?? "").trim();
    if (!isBulk && schemeId && !/^[a-z0-9_]{3,80}$/.test(schemeId)) {
      setValidationError("Scheme ID must be 3–80 lowercase letters, numbers, or underscores.");
      return;
    }
    const syn = raw.get("synthetic") ? "true" : "false";
    if (isBulk) {
      const bulk = new FormData();
      for (const f of files) bulk.append("files", f);
      bulk.set("synthetic", syn);
      bulkUpload.mutate(bulk);
    } else {
      raw.set("file", firstFile);
      raw.set("synthetic", syn);
      upload.mutate(raw);
    }
  }

  return (
    <Card>
      <h2 className="mb-2 text-xl font-semibold">{t("ingest.title")}</h2>
      <p className="mb-4 text-sm text-muted-foreground">
        Upload 1 GR (PDF/TXT) or select multiple files / a .zip archive to queue hundreds or 1,000+ GRs in the background for the rule engine.
      </p>
      <form onSubmit={submit} className="grid gap-4 sm:grid-cols-2" noValidate>
        <div className="sm:col-span-2">
          <Label htmlFor="gr-file">{t("ingest.file")}</Label>
          <Input
            id="gr-file"
            type="file"
            multiple
            accept="application/pdf,text/plain,.zip,application/zip"
            onChange={(e) => setFiles(Array.from(e.target.files ?? []))}
          />
          {files.length > 1 && (
            <p className="mt-1 text-xs text-muted-foreground">
              {files.length} files selected for background bulk ingestion.
            </p>
          )}
        </div>
        {!isBulk && (
          <>
            <div>
              <Label htmlFor="scheme_id">{t("ingest.schemeId")}</Label>
              <Input id="scheme_id" name="scheme_id" pattern="[a-z0-9_]{3,80}" />
            </div>
            <div>
              <Label htmlFor="title">{t("ingest.schemeTitle")}</Label>
              <Input id="title" name="title" />
            </div>
          </>
        )}
        <label className="flex items-center gap-2">
          <input type="checkbox" name="synthetic" className="h-5 w-5" />
          {t("ingest.synthetic")}
        </label>
        <div className="sm:col-span-2 space-y-3">
          <Button
            type="submit"
            disabled={files.length === 0 || upload.isPending || bulkUpload.isPending}
          >
            {upload.isPending || bulkUpload.isPending
              ? t("ingest.uploading")
              : isBulk
                ? `Queue ${files.length === 1 ? "ZIP" : `${files.length} GRs`} for rule extraction`
                : t("ingest.submit")}
          </Button>
          <FormError error={upload.error ?? bulkUpload.error} />
          {validationError && (
            <p role="alert" className="text-sm font-medium text-fail">
              {validationError}
            </p>
          )}
          {upload.data && (
            <p role="status">
              {upload.data.status === "done"
                ? t("ingest.done", { doc: upload.data.doc_id })
                : t("ingest.failed", { doc: upload.data.doc_id })}
            </p>
          )}
          {bulkUpload.data && (
            <div role="status" className="rounded-md bg-muted p-3 text-sm">
              <p className="font-medium">
                Queued {bulkUpload.data.queued} GR(s) for background rule extraction
                {bulkUpload.data.failed > 0 ? ` (${bulkUpload.data.failed} failed)` : ""}.
              </p>
              {bulkUpload.data.errors.length > 0 && (
                <ul className="mt-1 text-xs text-fail">
                  {bulkUpload.data.errors.slice(0, 5).map((e) => (
                    <li key={e.filename}>
                      {e.filename}: {e.reason}
                    </li>
                  ))}
                </ul>
              )}
            </div>
          )}
        </div>
      </form>
    </Card>
  );
}

export function ReviewQueuePage() {
  const { t } = useTranslation();
  const { data: tasks, isLoading, error } = useTasks();
  const [query, setQuery] = useState("");
  const [statusFilter, setStatusFilter] = useState("all");
  const q = query.trim().toLowerCase();
  const shown = (tasks ?? []).filter(
    (task) =>
      (statusFilter === "all" || task.status === statusFilter) &&
      (!q ||
        task.scheme_name.toLowerCase().includes(q) ||
        task.scheme_id.includes(q)),
  );

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow={t("roles.super_admin")}
        title={t("review.queueTitle")}
        description={t("review.queueIntro")}
      />
      {tasks && (
        <div className="grid gap-4 sm:grid-cols-3">
          <StatCard
            icon={Inbox}
            label={t("review.stats.open")}
            value={tasks.filter((x) => x.status === "open").length}
            tone="warn"
          />
          <StatCard
            icon={AlertOctagon}
            label={t("review.stats.withErrors")}
            value={
              tasks.filter((x) => x.status === "open" && x.errors > 0).length
            }
            tone="fail"
          />
          <StatCard
            icon={CheckCircle2}
            label={t("review.stats.published")}
            value={tasks.filter((x) => x.status === "published").length}
            tone="ok"
          />
        </div>
      )}
      <UploadForm />
      <Card>
        <div className="mb-4 flex flex-wrap items-center gap-3">
          <h2 className="mr-auto text-xl font-semibold">{t("review.tasks")}</h2>
          <Input
            aria-label={t("review.search")}
            placeholder={t("review.search")}
            className="max-w-xs"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
          />
          <select
            aria-label={t("review.statusFilter")}
            className="min-h-11 rounded-md border border-border bg-background px-2"
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
          >
            <option value="all">{t("review.allStatuses")}</option>
            {(["open", "approved", "published", "rejected"] as const).map(
              (st) => (
                <option key={st} value={st}>
                  {t(`review.status.${st}`)}
                </option>
              ),
            )}
          </select>
        </div>
        {isLoading && <p aria-busy="true">{t("common.loading")}</p>}
        <FormError error={error} />
        {tasks && tasks.length === 0 && <p>{t("review.empty")}</p>}
        {tasks && tasks.length > 0 && shown.length === 0 && (
          <p className="text-muted-foreground">{t("review.noMatch")}</p>
        )}
        {tasks && tasks.length > 0 && (
          <ul className="divide-y divide-border">
            {shown.map((task) => (
              <li
                key={task.id}
                className="flex flex-wrap items-center justify-between gap-3 py-3"
              >
                <div>
                  <Link
                    to={`/admin/review/tasks/${task.id}`}
                    className="font-medium underline"
                  >
                    {task.scheme_name}
                  </Link>
                  <p className="text-sm text-muted-foreground">
                    {t("review.versionLine", {
                      id: task.scheme_id,
                      version: task.version,
                      confidence: Math.round(task.confidence * 100),
                    })}
                    {task.has_changes && ` · ${t("review.changed")}`}
                    {task.synthetic && ` · ${t("review.syntheticTag")}`}
                  </p>
                </div>
                <div className="flex flex-wrap gap-2">
                  <StatusBadge
                    status={taskStatus(task)}
                    label={t(`review.status.${task.status}`)}
                  />
                  <span className="text-sm">
                    {t("review.flagCounts", {
                      errors: task.errors,
                      warnings: task.warnings,
                    })}
                  </span>
                </div>
              </li>
            ))}
          </ul>
        )}
      </Card>
    </div>
  );
}
