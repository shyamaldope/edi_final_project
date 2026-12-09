/**
 * Operator mode (SPEC F16): a CSC or college operator checks a walk-in citizen.
 * 1. The operator reads the consent text to the citizen and ticks the box.
 * 2. A temporary session is created (expires automatically).
 * 3. Upload documents, see results, print a checklist.
 * 4. "End session" deletes the citizen's documents and data.
 */
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { FormError } from "@/components/FormError";
import { StatusBadge } from "@/components/StatusBadge";
import { Button } from "@/components/ui/button";
import { PageHeader } from "@/components/PageHeader";
import { Card } from "@/components/ui/card";
import {
  checklistPath,
  type OperatorSession,
  useEndSession,
  useSessionDocuments,
  useSessionResults,
  useSessionUpload,
  useStartSession,
} from "@/features/operator/api";
import { download, schemeName, STATUS_BADGE } from "@/features/results/api";
import { fill } from "@/features/results/roadmapText";

export function OperatorPage() {
  const { t, i18n } = useTranslation();
  const [session, setSession] = useState<OperatorSession | null>(null);
  const [consent, setConsent] = useState(false);
  const start = useStartSession();

  if (session)
    return <ActiveSession session={session} onEnded={() => setSession(null)} />;

  return (
    <div>
      <PageHeader
        eyebrow={t("roles.operator")}
        title={t("operator.title")}
        description={t("operator.intro")}
      />
      <OperatorSteps current={0} />
      <Card className="max-w-3xl space-y-4">
        <div className="rounded-md border border-border bg-muted p-4">
          <p className="font-medium">{t("operator.readAloud")}</p>
          <p className="mt-2">{t("operator.consentText")}</p>
        </div>
        <label className="flex items-start gap-3">
          <input
            type="checkbox"
            className="mt-1 h-5 w-5"
            checked={consent}
            onChange={(e) => setConsent(e.target.checked)}
          />
          <span>{t("operator.consentBox")}</span>
        </label>
        <FormError error={start.error} />
        <Button
          disabled={!consent || start.isPending}
          onClick={() =>
            start.mutate(i18n.language, { onSuccess: (s) => setSession(s) })
          }
        >
          {t("operator.start")}
        </Button>
      </Card>
    </div>
  );
}

function ActiveSession({
  session,
  onEnded,
}: {
  session: OperatorSession;
  onEnded: () => void;
}) {
  const { t, i18n } = useTranslation();
  const documents = useSessionDocuments(session.id);
  const upload = useSessionUpload(session.id);
  const docs = documents.data ?? [];
  const results = useSessionResults(session.id, docs.length > 0);
  const end = useEndSession();

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow={t("roles.operator")}
        title={t("operator.sessionTitle", { id: session.id })}
      />
      <OperatorSteps current={results.data ? 2 : 1} />
      <Card className="space-y-3">
        <p className="text-sm text-muted-foreground">
          {t("operator.expires", {
            time: new Date(session.expires_at).toLocaleTimeString(),
          })}
        </p>
        <label className="flex flex-col gap-1">
          {t("operator.upload")}
          <input
            type="file"
            accept="image/*,application/pdf"
            capture="environment"
            onChange={(e) => {
              const file = e.target.files?.[0];
              if (file) upload.mutate(file);
              e.target.value = "";
            }}
          />
        </label>
        {upload.isPending && <p aria-busy="true">{t("documents.reading")}</p>}
        <FormError error={upload.error ?? documents.error} />
        <ul className="space-y-1">
          {docs.map((d) => (
            <li key={d.id} className="flex items-center gap-2">
              <StatusBadge
                status={
                  d.status === "ready"
                    ? "ok"
                    : d.status === "failed"
                      ? "fail"
                      : "warn"
                }
              />
              {d.doc_type
                ? t(`docTypes.${d.doc_type}`, d.doc_type)
                : t("documents.unknownType")}{" "}
              ({d.filename})
            </li>
          ))}
        </ul>
      </Card>

      {results.data && (
        <Card className="space-y-3">
          <h2 className="text-lg font-semibold">{t("operator.results")}</h2>
          <ul className="space-y-2">
            {results.data.results.map((r) => (
              <li
                key={r.scheme_id}
                className="flex flex-wrap items-center justify-between gap-2 border-b border-border pb-2"
              >
                <span>{schemeName(r.scheme_name, i18n.language)}</span>
                <StatusBadge
                  status={STATUS_BADGE[r.status]}
                  label={t(`results.status.${r.status}`)}
                />
              </li>
            ))}
          </ul>
          <h3 className="font-semibold">{t("operator.todo")}</h3>
          <ul className="list-disc pl-6">
            {results.data.roadmap.map((item) => {
              const text =
                item.text[i18n.language as "en" | "mr" | "hi"] ?? item.text.en;
              return text ? (
                <li key={item.key}>{fill(text.title, item, t)}</li>
              ) : null;
            })}
          </ul>
          <Button
            variant="outline"
            onClick={() =>
              void download(
                checklistPath(session.id, i18n.language),
                `checklist_${session.id}.pdf`,
              )
            }
          >
            {t("operator.checklist")}
          </Button>
        </Card>
      )}

      <Card className="space-y-2">
        <p className="text-sm text-muted-foreground">{t("operator.endHelp")}</p>
        <FormError error={end.error} />
        <Button
          variant="outline"
          disabled={end.isPending}
          onClick={() => {
            if (window.confirm(t("operator.endConfirm")))
              end.mutate(session.id, { onSuccess: onEnded });
          }}
        >
          {t("operator.end")}
        </Button>
      </Card>
    </div>
  );
}

/** Where the operator is in the walk-in flow: consent -> documents -> results + end. */
function OperatorSteps({ current }: { current: number }) {
  const { t } = useTranslation();
  const steps = ["consent", "documents", "results"] as const;
  return (
    <ol
      className="mb-6 flex flex-wrap gap-2"
      aria-label={t("operator.stepsLabel")}
    >
      {steps.map((key, i) => (
        <li
          key={key}
          aria-current={i === current ? "step" : undefined}
          className={
            i === current
              ? "rounded-full bg-primary px-4 py-1.5 text-sm font-semibold text-primary-foreground"
              : i < current
                ? "rounded-full bg-ok-soft px-4 py-1.5 text-sm font-semibold text-ok"
                : "rounded-full bg-muted px-4 py-1.5 text-sm text-muted-foreground"
          }
        >
          {i + 1}. {t(`operator.steps.${key}`)}
        </li>
      ))}
    </ol>
  );
}
