/**
 * Operator Assisted Application Sub-steps:
 * - SessionDocReviewCard: OCR/AI extracted fields review, confidence, edit, confirm, WhatChangedNote
 * - OperatorAutofillStep: Scheme-specific form autofill from profile + confirmed docs + manual edits
 * - OperatorReviewStep: Complete review + explicit citizen confirmation gate
 * - OperatorPortalStep: Honest Draft/Prepared/Handed-off status, PDF sheet/ZIP pack, official link, & real reference tracking
 */
import { CheckCircle2, Download, ExternalLink, FileText, Lock, Save, Trash2 } from "lucide-react";
import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";

import { FormError } from "@/components/FormError";
import { StatusBadge } from "@/components/StatusBadge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import {
  type ApplicationField,
  GOVERNMENT_STATUSES,
  type GovernmentStatus,
  type Workspace,
} from "@/features/applications/api";
import type { StudentDocument, WhatChanged } from "@/features/documents/api";
import { WhatChangedNote } from "@/features/documents/WhatChangedNote";
import {
  sessionPackPath,
  sessionSheetPath,
  useSessionApplicationAction,
  useSessionConfirmDoc,
  useSessionDeleteDoc,
  useSessionEditField,
} from "@/features/operator/api";
import { download, schemeName } from "@/features/results/api";

export function SessionDocReviewCard({
  sessionId,
  doc,
  onConfirmed,
}: {
  sessionId: number;
  doc: StudentDocument;
  onConfirmed: (changed: WhatChanged) => void;
}) {
  const { t } = useTranslation();
  const editField = useSessionEditField(sessionId, doc.id);
  const confirmDoc = useSessionConfirmDoc(sessionId, doc.id);
  const deleteDoc = useSessionDeleteDoc(sessionId, doc.id);
  const [editingId, setEditingId] = useState<number | null>(null);
  const [editVal, setEditVal] = useState("");

  const statusTone =
    doc.status === "failed"
      ? "fail"
      : doc.confirmed
        ? "ok"
        : doc.status === "ready"
          ? "warn"
          : "warn";

  const statusLabel =
    doc.status === "failed"
      ? t("operator.documents.statusInvalid")
      : doc.status !== "ready"
        ? t("operator.documents.statusProcessing")
        : doc.confirmed
          ? t("operator.documents.statusConfirmed")
          : t("operator.documents.statusNeedsReview");

  return (
    <div className="space-y-2 rounded-lg border border-border p-3" data-testid={`op-doc-${doc.id}`}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <FileText className="h-4 w-4 text-muted-foreground" aria-hidden="true" />
          <span className="font-medium">
            {doc.doc_type ? t(`docTypes.${doc.doc_type}`, doc.doc_type) : t("documents.unknownType")}
          </span>
          <span className="text-xs text-muted-foreground">({doc.filename})</span>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <StatusBadge status={statusTone} label={statusLabel} />
          <Button
            variant="outline"
            disabled={deleteDoc.isPending}
            onClick={() => deleteDoc.mutate()}
          >
            <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
          </Button>
        </div>
      </div>

      {doc.fields.length > 0 && (
        <div className="space-y-1.5 border-t border-border pt-2 text-sm">
          {doc.fields.map((f) => (
            <div key={f.id} className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <span className="font-medium">{t(`fields.${f.name}`, f.name)}:</span>{" "}
                {editingId === f.id ? (
                  <span className="inline-flex items-center gap-1">
                    <Input
                      className="h-8 w-44"
                      value={editVal}
                      onChange={(e) => setEditVal(e.target.value)}
                    />
                    <Button
                      variant="outline"
                      disabled={editField.isPending}
                      onClick={() =>
                        editField.mutate(
                          { fieldId: f.id, value: editVal },
                          { onSuccess: () => setEditingId(null) },
                        )
                      }
                    >
                      {t("common.save", "Save")}
                    </Button>
                  </span>
                ) : (
                  <span>{f.value === null || f.value === undefined ? "–" : String(f.value)}</span>
                )}
                {f.confidence !== null && f.confidence !== undefined && (
                  <span className="ml-2 text-xs text-muted-foreground">
                    ({Math.round(f.confidence * 100)}%)
                  </span>
                )}
              </div>
              {editingId !== f.id && (
                <button
                  type="button"
                  className="text-xs underline"
                  onClick={() => {
                    setEditingId(f.id);
                    setEditVal(f.value === null || f.value === undefined ? "" : String(f.value));
                  }}
                >
                  {t("common.edit", "Edit")}
                </button>
              )}
            </div>
          ))}
        </div>
      )}

      <FormError error={editField.error ?? confirmDoc.error ?? deleteDoc.error} />

      {doc.status === "ready" && !doc.confirmed && (
        <div className="pt-1">
          <Button
            disabled={confirmDoc.isPending}
            onClick={() =>
              confirmDoc.mutate(undefined, {
                onSuccess: (updated) => {
                  if (updated.what_changed) onConfirmed(updated.what_changed);
                },
              })
            }
          >
            <CheckCircle2 className="mr-1.5 h-4 w-4" aria-hidden="true" />
            {t("operator.documents.confirmValues")}
          </Button>
        </div>
      )}
    </div>
  );
}

export function OperatorAutofillStep({
  sessionId,
  schemeId,
  workspace,
  isLoading,
  error,
  onBack,
  onNext,
}: {
  sessionId: number;
  schemeId: string;
  workspace: Workspace | undefined;
  isLoading: boolean;
  error: unknown;
  onBack: () => void;
  onNext: () => void;
}) {
  const { t, i18n } = useTranslation();
  const act = useSessionApplicationAction(sessionId, schemeId);
  const [draft, setDraft] = useState<Record<string, unknown>>({});

  const formFields: ApplicationField[] =
    workspace?.sections && workspace.sections.length > 0
      ? workspace.sections.flatMap((s) => s.fields)
      : (workspace?.fields ?? []).map((f) => ({
          field: f.field,
          type: "string" as const,
          values: null,
          unit: null,
          value: f.value,
          source: f.source,
          document_type: f.document_type,
          locked: f.source === "document",
          required: false,
          rule_result: f.rule_result,
        }));

  useEffect(() => {
    if (!workspace) return;
    const init: Record<string, unknown> = {};
    for (const f of formFields) {
      if (!f.locked) init[f.field] = f.value ?? "";
    }
    setDraft(init);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [workspace]);

  if (isLoading) return <p aria-busy="true">{t("common.loading")}</p>;
  if (error || !workspace) return <FormError error={error} />;

  const sourceLabel = (f: ApplicationField) => {
    const doc = f.document_type ? ` (${t(`docTypes.${f.document_type}`, f.document_type)})` : "";
    if (f.source === "document") return `${t("valueStatus.from_document", "From document")}${doc}`;
    if (f.source === "typed") return t("valueStatus.typed", "From profile");
    if (f.source === "derived") return t("valueStatus.derived", "Derived");
    if (f.source === "draft") return t("operator.autofill.manualDraft", "Draft");
    return t("operator.autofill.needsInput", "Needs manual input");
  };

  function handleSaveAndNext() {
    const cleaned: Record<string, unknown> = {};
    for (const f of formFields) {
      if (f.locked) continue;
      const raw = draft[f.field];
      if (raw === "" || raw === undefined) cleaned[f.field] = null;
      else if (f.type === "boolean") cleaned[f.field] = raw === true || raw === "true";
      else if (f.type === "integer") cleaned[f.field] = Number.parseInt(String(raw), 10);
      else if (f.type === "number") cleaned[f.field] = Number(raw);
      else cleaned[f.field] = raw;
    }
    act.mutate({ action: "save_draft", draft: cleaned }, { onSuccess: onNext });
  }

  return (
    <div className="space-y-4">
      <Card className="space-y-4">
        <div>
          <h2 className="text-lg font-semibold">
            {t("operator.autofill.title", { name: schemeName(workspace.scheme_name, i18n.language) })}
          </h2>
          <p className="text-sm text-muted-foreground">{t("operator.autofill.intro")}</p>
        </div>

        {workspace.missing_fields.length > 0 && (
          <p className="rounded-md border border-warn/40 bg-warn-soft p-3 text-sm text-warn">
            {t("operator.autofill.missingAlert", {
              fields: workspace.missing_fields.map((f) => t(`fields.${f}`, f)).join(", "),
            })}
          </p>
        )}

        <div className="grid gap-4 sm:grid-cols-2">
          {formFields.map((f) => (
            <label key={f.field} className="flex flex-col gap-1 text-sm">
              <span className="flex flex-wrap items-center justify-between gap-1 font-medium">
                <span>
                  {t(`fields.${f.field}`, f.field)}
                  {f.required && <span className="ml-1 text-fail">*</span>}
                </span>
                <span className="inline-flex items-center gap-1 text-xs font-normal text-muted-foreground">
                  {f.locked && <Lock className="h-3 w-3" aria-hidden="true" />}
                  {sourceLabel(f)}
                </span>
              </span>

              {f.locked ? (
                <Input disabled value={f.value === null || f.value === undefined ? "–" : String(f.value)} />
              ) : f.type === "enum" || f.type === "boolean" ? (
                <select
                  className="min-h-11 rounded-md border border-border bg-background px-3"
                  value={draft[f.field] === undefined || draft[f.field] === null ? "" : String(draft[f.field])}
                  onChange={(e) => setDraft({ ...draft, [f.field]: e.target.value })}
                >
                  <option value="">{t("common.select", "Select…")}</option>
                  {(f.type === "boolean" ? ["true", "false"] : (f.values ?? [])).map((v) => (
                    <option key={v} value={v}>
                      {f.type === "boolean"
                        ? t(v === "true" ? "common.yes" : "common.no")
                        : t(`values.${f.field}.${v}`, v)}
                    </option>
                  ))}
                </select>
              ) : (
                <Input
                  type={f.type === "integer" || f.type === "number" ? "number" : f.type === "date" ? "date" : "text"}
                  value={draft[f.field] === undefined || draft[f.field] === null ? "" : String(draft[f.field])}
                  onChange={(e) => setDraft({ ...draft, [f.field]: e.target.value })}
                />
              )}
            </label>
          ))}
        </div>

        <FormError error={act.error} />
      </Card>

      <div className="flex flex-wrap justify-between gap-2">
        <Button variant="outline" onClick={onBack}>
          {t("common.back", "Back")}
        </Button>
        <Button disabled={act.isPending} onClick={handleSaveAndNext}>
          <Save className="mr-1.5 h-4 w-4" aria-hidden="true" />
          {t("operator.autofill.saveAndReview")}
        </Button>
      </div>
    </div>
  );
}

export function OperatorReviewStep({
  sessionId,
  schemeId,
  workspace,
  onBack,
  onNext,
}: {
  sessionId: number;
  schemeId: string;
  workspace: Workspace | undefined;
  onBack: () => void;
  onNext: () => void;
}) {
  const { t, i18n } = useTranslation();
  const act = useSessionApplicationAction(sessionId, schemeId);
  const [confirmed, setConfirmed] = useState(false);

  if (!workspace) return null;

  const reviewFields =
    workspace.sections && workspace.sections.length > 0
      ? workspace.sections.flatMap((s) => s.fields)
      : workspace.fields;

  return (
    <div className="space-y-4">
      <Card className="space-y-4">
        <h2 className="text-lg font-semibold">
          {t("operator.review.title", { name: schemeName(workspace.scheme_name, i18n.language) })}
        </h2>

        <dl className="grid gap-2 text-sm sm:grid-cols-2">
          {reviewFields.map((f) => (
            <div key={f.field} className="rounded border border-border p-2">
              <dt className="text-xs text-muted-foreground">{t(`fields.${f.field}`, f.field)}</dt>
              <dd className="font-medium">
                {f.value === null || f.value === undefined || f.value === "" ? "–" : String(f.value)}
              </dd>
            </div>
          ))}
        </dl>

        <label className="flex items-start gap-3 rounded-lg border border-primary/30 bg-primary/5 p-3 text-sm">
          <input
            type="checkbox"
            className="mt-1 h-5 w-5"
            checked={confirmed}
            onChange={(e) => setConfirmed(e.target.checked)}
          />
          <span>{t("operator.review.confirmGate")}</span>
        </label>

        <FormError error={act.error} />
      </Card>

      <div className="flex flex-wrap justify-between gap-2">
        <Button variant="outline" onClick={onBack}>
          {t("common.back", "Back")}
        </Button>
        <Button
          disabled={!confirmed || act.isPending}
          onClick={() => act.mutate({ action: "approve", confirm: true }, { onSuccess: onNext })}
        >
          {t("operator.review.approveAndContinue")}
        </Button>
      </div>
    </div>
  );
}

export function OperatorPortalStep({
  sessionId,
  schemeId,
  workspace,
  lang,
  onBack,
  onNext,
}: {
  sessionId: number;
  schemeId: string;
  workspace: Workspace | undefined;
  lang: string;
  onBack: () => void;
  onNext: () => void;
}) {
  const { t } = useTranslation();
  const act = useSessionApplicationAction(sessionId, schemeId);
  const [reference, setReference] = useState(workspace?.official_reference ?? "");
  const [govStatus, setGovStatus] = useState<GovernmentStatus>(
    (workspace?.government_status as GovernmentStatus) ?? "not_reported",
  );

  if (!workspace) return null;

  return (
    <div className="space-y-4">
      <Card className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-lg font-semibold">{t("operator.portal.title")}</h2>
          <StatusBadge
            status={workspace.stage === "handed_off" ? "ok" : "warn"}
            label={t(`apply.prepStatus.${workspace.stage}`, workspace.stage)}
          />
        </div>

        <p className="rounded-md border border-warn/40 bg-warn-soft p-3 text-sm text-warn">
          {t("operator.portal.honestLimit")}
        </p>

        <div className="flex flex-wrap gap-2">
          <Button
            variant="outline"
            onClick={() =>
              void download(sessionSheetPath(sessionId, schemeId, lang), `application-sheet-${schemeId}.pdf`)
            }
          >
            <Download className="mr-1.5 h-4 w-4" aria-hidden="true" />
            {t("operator.portal.downloadSheet")}
          </Button>
          <Button
            variant="outline"
            onClick={() =>
              void download(sessionPackPath(sessionId, schemeId), `application-pack-${schemeId}.zip`)
            }
          >
            <Download className="mr-1.5 h-4 w-4" aria-hidden="true" />
            {t("operator.portal.downloadPack")}
          </Button>
          {workspace.official_link && (
            <Button
              disabled={act.isPending}
              onClick={() =>
                act.mutate(
                  { action: "hand_off" },
                  {
                    onSuccess: (res) => {
                      if (res.official_link) window.open(res.official_link, "_blank", "noopener,noreferrer");
                    },
                  },
                )
              }
            >
              <ExternalLink className="mr-1.5 h-4 w-4" aria-hidden="true" />
              {t("operator.portal.openPortal")}
            </Button>
          )}
        </div>

        <div className="grid gap-3 border-t border-border pt-4 sm:grid-cols-2">
          <label className="flex flex-col gap-1 text-sm">
            <span className="font-medium">{t("operator.portal.referenceLabel")}</span>
            <div className="flex gap-2">
              <Input
                value={reference}
                onChange={(e) => setReference(e.target.value)}
                placeholder="e.g. MAHA2026-12345"
              />
              <Button
                variant="outline"
                disabled={act.isPending || !reference.trim()}
                onClick={() => act.mutate({ action: "reference", reference: reference.trim() })}
              >
                {t("common.save", "Save")}
              </Button>
            </div>
          </label>

          <label className="flex flex-col gap-1 text-sm">
            <span className="font-medium">{t("operator.portal.statusLabel")}</span>
            <div className="flex gap-2">
              <select
                className="min-h-11 flex-1 rounded-md border border-border bg-background px-3"
                value={govStatus}
                onChange={(e) => setGovStatus(e.target.value as GovernmentStatus)}
              >
                {GOVERNMENT_STATUSES.map((s) => (
                  <option key={s} value={s}>
                    {t(`applications.govStatus.${s}`, s)}
                  </option>
                ))}
              </select>
              <Button
                variant="outline"
                disabled={act.isPending}
                onClick={() => act.mutate({ action: "government_status", status: govStatus })}
              >
                {t("common.save", "Save")}
              </Button>
            </div>
          </label>
        </div>

        <FormError error={act.error} />
      </Card>

      <div className="flex flex-wrap justify-between gap-2">
        <Button variant="outline" onClick={onBack}>
          {t("common.back", "Back")}
        </Button>
        <Button onClick={onNext}>{t("operator.portal.toReport")}</Button>
      </div>
    </div>
  );
}

export { WhatChangedNote };
