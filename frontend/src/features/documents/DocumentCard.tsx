/**
 * One document: the image with a coloured box over every value that was read
 * (SPEC F3: green = OK, amber = please check, red = not read), and the list of
 * values. Click a box or a value to highlight it; edit a value; confirm when all
 * values are right. Boxes are stored as page fractions, so they fit any size.
 */
import { Pencil, Trash2 } from "lucide-react";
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
  useDocumentAction,
} from "./api";
import { editText, formatFieldValue } from "./format";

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

  useEffect(() => {
    if (!doc.image_available) return;
    let current: string | null = null;
    apiBlobUrl(`/api/documents/${doc.id}/pages/1`)
      .then((u) => {
        current = u;
        setUrl(u);
      })
      .catch(() => setFailed(true));
    return () => {
      if (current) URL.revokeObjectURL(current);
    };
  }, [doc.id, doc.image_available]);

  if (doc.source === "digilocker") return <p className="text-muted-foreground">{t("documents.fromDigilocker")}</p>;
  if (!doc.image_available) return <p className="text-muted-foreground">{t("documents.imageDeleted")}</p>;
  if (failed) return <p role="alert">{t("errors.generic")}</p>;
  if (!url) return <p aria-busy="true">{t("common.loading")}</p>;

  const boxes = doc.fields.filter((f) => f.bbox && f.page === 1);
  return (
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
          </div>
        </div>
      )}

      <FormError error={action.error} />
      <div className="flex flex-wrap gap-2">
        {doc.status === "ready" && !doc.confirmed && (
          <Button onClick={() => action.mutate({ kind: "confirm", docId: doc.id })} disabled={action.isPending}>
            {t("documents.confirm")}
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
