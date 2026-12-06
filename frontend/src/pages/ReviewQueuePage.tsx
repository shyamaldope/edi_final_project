/**
 * Reviewer home (SPEC F15): upload a GR, then see the review queue.
 * Every uploaded GR becomes a draft that waits here for a human decision.
 */
import { type FormEvent, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";

import { FormError } from "@/components/FormError";
import { StatusBadge, type Status } from "@/components/StatusBadge";
import { Button } from "@/components/ui/button";
import { Card, CardTitle } from "@/components/ui/card";
import { Input, Label } from "@/components/ui/input";
import { type TaskSummary, useTasks, useUploadGr } from "@/features/review/api";

function taskStatus(task: TaskSummary): Status {
  if (task.status === "published") return "ok";
  if (task.status === "rejected" || task.errors > 0) return "fail";
  return "warn";
}

function UploadForm() {
  const { t } = useTranslation();
  const upload = useUploadGr();
  const [file, setFile] = useState<File | null>(null);

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!file) return;
    const data = new FormData(event.currentTarget);
    data.set("file", file);
    data.set("synthetic", data.get("synthetic") ? "true" : "false");
    upload.mutate(data);
  }

  return (
    <Card>
      <h2 className="mb-4 text-xl font-semibold">{t("ingest.title")}</h2>
      <form onSubmit={submit} className="grid gap-4 sm:grid-cols-2">
        <div className="sm:col-span-2">
          <Label htmlFor="gr-file">{t("ingest.file")}</Label>
          <Input
            id="gr-file"
            type="file"
            accept="application/pdf,text/plain"
            onChange={(e) => setFile(e.target.files?.[0] ?? null)}
          />
        </div>
        <div>
          <Label htmlFor="scheme_id">{t("ingest.schemeId")}</Label>
          <Input id="scheme_id" name="scheme_id" pattern="[a-z0-9_]{3,80}" />
        </div>
        <div>
          <Label htmlFor="title">{t("ingest.schemeTitle")}</Label>
          <Input id="title" name="title" />
        </div>
        <label className="flex items-center gap-2">
          <input type="checkbox" name="synthetic" className="h-5 w-5" />
          {t("ingest.synthetic")}
        </label>
        <div className="sm:col-span-2 space-y-3">
          <Button type="submit" disabled={!file || upload.isPending}>
            {upload.isPending ? t("ingest.uploading") : t("ingest.submit")}
          </Button>
          <FormError error={upload.error} />
          {upload.data && (
            <p role="status">
              {upload.data.status === "done"
                ? t("ingest.done", { doc: upload.data.doc_id })
                : t("ingest.failed", { doc: upload.data.doc_id })}
            </p>
          )}
        </div>
      </form>
    </Card>
  );
}

export function ReviewQueuePage() {
  const { t } = useTranslation();
  const { data: tasks, isLoading, error } = useTasks();

  return (
    <div className="space-y-6">
      <CardTitle>{t("review.queueTitle")}</CardTitle>
      <UploadForm />
      <Card>
        <h2 className="mb-4 text-xl font-semibold">{t("review.tasks")}</h2>
        {isLoading && <p aria-busy="true">{t("common.loading")}</p>}
        <FormError error={error} />
        {tasks && tasks.length === 0 && <p>{t("review.empty")}</p>}
        {tasks && tasks.length > 0 && (
          <ul className="divide-y divide-border">
            {tasks.map((task) => (
              <li key={task.id} className="flex flex-wrap items-center justify-between gap-3 py-3">
                <div>
                  <Link to={`/reviewer/tasks/${task.id}`} className="font-medium underline">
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
                  <StatusBadge status={taskStatus(task)} label={t(`review.status.${task.status}`)} />
                  <span className="text-sm">
                    {t("review.flagCounts", { errors: task.errors, warnings: task.warnings })}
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
