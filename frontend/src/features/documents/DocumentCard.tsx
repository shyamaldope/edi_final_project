/**
 * One document: the image with a coloured box over every value that was read
 * (SPEC F3: green = OK, amber = please check, red = not read), and the list of
 * values. Click a box or a value to highlight it; edit a value; confirm when all
 * values are right. Boxes are stored as page fractions, so they fit any size.
 *
 * Gemini (optional, with the student's "ai_cloud" consent) may read a value from the
 * image only (Marathi text the offline OCR cannot read): such a value has no box and is
 * marked "read by AI, check it". Values the reader did not find can be typed in.
 * Nothing here is official verification; values count only after "Confirm".
 */
import { Pencil, Plus, Sparkles, Trash2 } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";

import { apiBlobUrl } from "@/api/client";
import { FormError } from "@/components/FormError";
import { type Status, StatusBadge } from "@/components/StatusBadge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { cn } from "@/lib/utils";

import {
  DOC_TYPES,
  type ExtractedField,
  type StudentDocument,
  documentStatus,
  fieldStatus,
  isImageOnly,
  useDocumentAction,
} from "./api";
import { editText, formatFieldValue } from "./format";
import { WhatChangedNote } from "./WhatChangedNote";

const BOX_COLOURS: Record<Status, string> = {
  ok: "stroke-ok",
  warn: "stroke-warn",
  fail: "stroke-fail",
};

function DocumentImage({
  doc,
  selected,
  onSelect,
}: {
  doc: StudentDocument;
  selected: number | null;
  onSelect: (id: number) => void;
}) {
  const { t } = useTranslation();
  const [url, setUrl] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);
  const [page, setPage] = useState(1);

  useEffect(() => {
    if (!doc.image_available) return;
    let current: string | null = null;
    apiBlobUrl(`/api/documents/${doc.id}/pages/${page}`)
      .then((u) => {
        current = u;
        setUrl(u);
      })
      .catch(() => setFailed(true));
    return () => {
      if (current) URL.revokeObjectURL(current);
    };
  }, [doc.id, doc.image_available, page]);

  if (doc.source === "digilocker") return <p className="text-muted-foreground">{t("documents.fromDigilocker")}</p>;
  if (!doc.image_available) return <p className="text-muted-foreground">{t("documents.imageDeleted")}</p>;
  if (failed) return <p role="alert">{t("errors.generic")}</p>;
  if (!url) return <p aria-busy="true">{t("common.loading")}</p>;

  const boxes = doc.fields.filter((f) => f.bbox && f.page === page);
  const pageCount = Math.max(doc.page_count, 1);
  return (
    <div>
    {pageCount > 1 && (
      <div className="mb-2 flex flex-wrap gap-2" role="group" aria-label={t("documents.pages")}>
        {Array.from({ length: pageCount }, (_, i) => i + 1).map((n) => (
          <Button
            key={n}
            variant={n === page ? "default" : "outline"}
            aria-pressed={n === page}
            onClick={() => setPage(n)}
          >
            {t("documents.page", { page: n })}
          </Button>
        ))}
      </div>
    )}
    <div className="relative">
      <img src={url} alt={t("documents.imageAlt")} className="w-full rounded border border-border" />
      <svg
        className="absolute inset-0 h-full w-full"
        viewBox="0 0 1 1"
        preserveAspectRatio="none"
        aria-hidden="true"
      >
        {boxes.map((f) => {
          const [x0, y0, x1, y1] = f.bbox ?? [0, 0, 0, 0];
          return (
            <rect
              key={f.id}
              x={x0 - 0.005}
              y={y0 - 0.004}
              width={x1 - x0 + 0.01}
              height={y1 - y0 + 0.008}
              className={cn(
                "cursor-pointer fill-transparent",
                BOX_COLOURS[fieldStatus(f)],
                selected === f.id && "fill-primary/20",
              )}
              strokeWidth={selected === f.id ? 4 : 2}
              vectorEffect="non-scaling-stroke"
              onClick={() => onSelect(f.id)}
            />
          );
        })}
      </svg>
    </div>
    </div>
  );
}

function FieldRow({
  doc,
  field,
  selected,
  onSelect,
}: {
  doc: StudentDocument;
  field: ExtractedField;
  selected: boolean;
  onSelect: () => void;
}) {
  const { t } = useTranslation();
  const action = useDocumentAction();
  const [editing, setEditing] = useState(false);
  const [text, setText] = useState("");
  const status = fieldStatus(field);

  return (
    <li
      className={cn("rounded-md border border-border p-3", selected && "ring-2 ring-primary")}
      data-field={field.name}
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <button type="button" className="text-left" onClick={onSelect}>
          <span className="block text-sm text-muted-foreground">{t(`fields.${field.name}`, field.name)}</span>
          <span className="block font-medium">{formatFieldValue(field.name, field.value, t)}</span>
        </button>
        <div className="flex items-center gap-2">
          <StatusBadge
            status={status}
            label={
              field.user_edited
                ? t("documents.youTyped")
                : isImageOnly(field) && status !== "fail"
                  ? t("documents.ai.imageOnlyBadge", { value: Math.round(field.confidence * 100) })
                : status === "fail"
                  ? t("documents.notRead")
                  : t("documents.confidence", { value: Math.round(field.confidence * 100) })
            }
          />
          <Button
            variant="ghost"
            aria-label={t("documents.edit", { field: t(`fields.${field.name}`, field.name) })}
            onClick={() => {
              setText(editText(field.name, field.value));
              setEditing(true);
            }}
          >
            <Pencil aria-hidden="true" className="h-4 w-4" />
          </Button>
        </div>
      </div>
      {isImageOnly(field) && (
        <p className="mt-1 flex items-center gap-1 text-xs text-warn" data-testid="image-only">
          <Sparkles aria-hidden="true" className="h-3 w-3" />
          {t("documents.ai.imageOnly")}
        </p>
      )}
      {field.raw_text && (
        <p className="mt-1 text-xs text-muted-foreground">{t("documents.printed", { text: field.raw_text })}</p>
      )}
      {editing && (
        <form
          className="mt-2 flex flex-wrap gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            action.mutate(
              { kind: "edit", docId: doc.id, fieldId: field.id, value: text },
              { onSuccess: () => setEditing(false) },
            );
          }}
        >
          <Input
            aria-label={t(`fields.${field.name}`, field.name)}
            value={text}
            onChange={(e) => setText(e.target.value)}
            className="max-w-xs"
          />
          <Button type="submit" disabled={action.isPending}>
            {t("common.save")}
          </Button>
          <Button type="button" variant="ghost" onClick={() => setEditing(false)}>
            {t("common.cancel")}
          </Button>
          {action.error && (
            <p role="alert" className="w-full text-fail">
              {t("documents.invalidValue")}
            </p>
          )}
        </form>
      )}
    </li>
  );
}

/** Which reader read this document, and why the AI was not used, if it was not. */
function ReaderNotice({ doc }: { doc: StudentDocument }) {
  const { t } = useTranslation();
  const info = doc.extract_info;
  if (!info || doc.status !== "ready") return null;
  const usedAi = info.reader === "gemini";
  return (
    <div className="space-y-1 text-sm" data-testid="reader-notice">
      <p className="flex items-center gap-1 text-muted-foreground">
        {usedAi && <Sparkles aria-hidden="true" className="h-4 w-4" />}
        {usedAi ? t("documents.ai.readByAi") : t("documents.ai.readLocal")}
      </p>
      {info.ai_skipped === "no_consent" && (
        <p role="status" className="rounded-md bg-warn-soft p-2 text-warn">
          {t("documents.ai.skippedNoConsent")}
        </p>
      )}
      {info.fallback && (
        <p role="status" className="rounded-md bg-warn-soft p-2 text-warn">
          {t(`documents.ai.fallback.${info.fallback}`, t("documents.ai.fallback.other"))}
        </p>
      )}
      {info.readable === false && (
        <p role="status" className="rounded-md bg-warn-soft p-2 text-warn">
          {t("documents.ai.unreadable")}
        </p>
      )}
    </div>
  );
}

/** Values this document type gives that were not read: the student types them in. */
function MissingFields({ doc }: { doc: StudentDocument }) {
  const { t } = useTranslation();
  const action = useDocumentAction();
  const [open, setOpen] = useState<string | null>(null);
  const [text, setText] = useState("");
  if (doc.status !== "ready" || doc.missing_fields.length === 0) return null;
  return (
    <div className="space-y-2" data-testid="missing-fields">
      <p className="text-sm font-medium">{t("documents.missing.title")}</p>
      <ul className="space-y-2">
        {doc.missing_fields.map((name) => (
          <li key={name} className="rounded-md border border-dashed border-border p-3" data-missing={name}>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span>{t(`fields.${name}`, name)}</span>
              {open !== name && (
                <Button
                  variant="outline"
                  onClick={() => {
                    setOpen(name);
                    setText("");
                    action.reset();
                  }}
                >
                  <Plus aria-hidden="true" className="h-4 w-4" />
                  {t("documents.missing.add")}
                </Button>
              )}
            </div>
            {open === name && (
              <form
                className="mt-2 flex flex-wrap gap-2"
                onSubmit={(e) => {
                  e.preventDefault();
                  action.mutate(
                    { kind: "add", docId: doc.id, name, value: text },
                    { onSuccess: () => setOpen(null) },
                  );
                }}
              >
                <Input
                  aria-label={t(`fields.${name}`, name)}
                  value={text}
                  onChange={(e) => setText(e.target.value)}
                  className="max-w-xs"
                  required
                />
                <Button type="submit" disabled={action.isPending}>
                  {t("common.save")}
                </Button>
                <Button type="button" variant="ghost" onClick={() => setOpen(null)}>
                  {t("common.cancel")}
                </Button>
                {action.error && (
                  <p role="alert" className="w-full text-fail">
                    {t("documents.invalidValue")}
                  </p>
                )}
              </form>
            )}
          </li>
        ))}
      </ul>
      <p className="text-xs text-muted-foreground">{t("documents.missing.hint")}</p>
    </div>
  );
}

/** focusFieldId: open with this value highlighted (link from the decision trace). */
export function DocumentCard({ doc, focusFieldId }: { doc: StudentDocument; focusFieldId?: number }) {
  const { t } = useTranslation();
  const action = useDocumentAction();
  const [selected, setSelected] = useState<number | null>(focusFieldId ?? null);
  const cardRef = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (focusFieldId !== undefined) cardRef.current?.scrollIntoView?.({ behavior: "smooth", block: "start" });
  }, [focusFieldId]);
  const status = documentStatus(doc);
  const title = doc.doc_type ? t(`docTypes.${doc.doc_type}`) : t("documents.unknownType");
  const qualityWarnings = doc.quality?.issues.filter((i) => i.severity === "warn") ?? [];

  return (
    <Card ref={cardRef} className="space-y-4" data-testid={`document-${doc.id}`}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h3 className="text-lg font-semibold">{title}</h3>
          <p className="text-sm text-muted-foreground">{doc.filename}</p>
        </div>
        <StatusBadge
          status={status}
          label={
            doc.status === "failed"
              ? t("documents.failed")
              : doc.confirmed
                ? t("documents.confirmed")
                : t("documents.needsCheck")
          }
        />
      </div>

      {doc.status === "failed" && (
        <p role="alert">{t(`documents.errors.${doc.error ?? "processing_failed"}`, t("errors.generic"))}</p>
      )}

      <ReaderNotice doc={doc} />

      {doc.duplicate_of ? (
        <p role="status" className="rounded-md bg-warn-soft p-2 text-sm text-warn" data-testid="duplicate-warning">
          {t("documents.duplicate")}{" "}
          <a href={`#doc-${doc.duplicate_of}`} className="font-medium underline">
            {t("documents.duplicateOpen")}
          </a>
        </p>
      ) : null}

      {doc.qr && (
        <p className="text-sm" data-testid="qr-status">
          {doc.qr.verified
            ? t("consistency.qr.verified", { last4: doc.qr.aadhaar_last4 ?? "" })
            : t(`consistency.qr.${doc.qr.found ? "notVerified" : "notFound"}`)}
        </p>
      )}

      {qualityWarnings.map((i) => (
        <p key={i.code} className="rounded-md bg-warn-soft p-2 text-warn">
          {t(`quality.${i.code}`)}
        </p>
      ))}

      <label className="block">
        <span className="text-sm">{t("documents.typeLabel")}</span>
        <select
          className="mt-1 block min-h-11 w-full max-w-sm rounded-md border border-border bg-background px-3"
          value={doc.doc_type ?? ""}
          onChange={(e) => action.mutate({ kind: "type", docId: doc.id, docType: e.target.value })}
        >
          {!doc.doc_type && <option value="">{t("documents.unknownType")}</option>}
          {DOC_TYPES.map((type) => (
            <option key={type} value={type}>
              {t(`docTypes.${type}`)}
            </option>
          ))}
        </select>
      </label>

      {doc.status === "ready" && (
        <div className="grid gap-4 lg:grid-cols-2">
          <DocumentImage doc={doc} selected={selected} onSelect={setSelected} />
          <div className="space-y-3">
            {doc.fields.length === 0 ? (
              <p>{t("documents.noFields")}</p>
            ) : (
              <ul className="space-y-2">
                {doc.fields.map((f) => (
                  <FieldRow
                    key={f.id}
                    doc={doc}
                    field={f}
                    selected={selected === f.id}
                    onSelect={() => setSelected(f.id)}
                  />
                ))}
              </ul>
            )}
            <MissingFields doc={doc} />
          </div>
        </div>
      )}

      {doc.status === "ready" && !doc.confirmed && (
        <p className="text-sm text-muted-foreground">{t("documents.confirmHint")}</p>
      )}
      <FormError error={action.error} />
      {action.variables?.kind === "confirm" && action.data?.what_changed && (
        <WhatChangedNote changed={action.data.what_changed} />
      )}
      <div className="flex flex-wrap gap-2">
        {doc.status === "ready" && !doc.confirmed && (
          <Button onClick={() => action.mutate({ kind: "confirm", docId: doc.id })} disabled={action.isPending}>
            {t("documents.confirm")}
          </Button>
        )}
        {doc.status === "ready" &&
          doc.source !== "digilocker" &&
          doc.image_available &&
          (doc.fields.length === 0 || doc.extract_info?.ai_skipped === "no_consent" || Boolean(doc.extract_info?.fallback)) && (
            <Button
              variant="outline"
              disabled={action.isPending}
              onClick={() => action.mutate({ kind: "reread", docId: doc.id })}
            >
              <Sparkles aria-hidden="true" className="h-4 w-4" />
              {t("documents.ai.reread")}
            </Button>
          )}
        <Button
          variant="outline"
          onClick={() => {
            if (window.confirm(t("documents.deleteConfirm"))) action.mutate({ kind: "delete", docId: doc.id });
          }}
        >
          <Trash2 aria-hidden="true" className="h-4 w-4" />
          {t("documents.delete")}
        </Button>
      </div>
    </Card>
  );
}
