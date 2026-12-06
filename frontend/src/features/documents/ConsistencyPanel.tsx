/**
 * Cross-document check (SPEC F3-F4): every problem found between the student's
 * documents, worst first. For a mismatch, "Compare" opens a side-by-side view:
 * both documents with the value's box highlighted, and the two values with the
 * differing characters marked.
 *
 * The checker is deterministic code on the backend; this component only shows it.
 */
import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";

import { apiBlobUrl } from "@/api/client";
import { FormError } from "@/components/FormError";
import { StatusBadge } from "@/components/StatusBadge";
import { Button } from "@/components/ui/button";
import { Card, CardTitle } from "@/components/ui/card";

import { type ConsistencyIssue, type DiffSegment, type IssueRef, useConsistency } from "./api";
import { formatFieldValue } from "./format";

/** The page image with ONE highlighted box (the value being compared). */
function HighlightedPage({ item }: { item: IssueRef }) {
  const { t } = useTranslation();
  const [url, setUrl] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let current: string | null = null;
    apiBlobUrl(`/api/documents/${item.document_id}/pages/${item.page}`)
      .then((u) => {
        current = u;
        setUrl(u);
      })
      .catch(() => setFailed(true)); // e.g. the original was already deleted (24 h)
    return () => {
      if (current) URL.revokeObjectURL(current);
    };
  }, [item.document_id, item.page]);

  if (failed) return <p className="text-sm text-muted-foreground">{t("documents.imageDeleted")}</p>;
  if (!url) return <p aria-busy="true">{t("common.loading")}</p>;
  const [x0, y0, x1, y1] = item.bbox ?? [0, 0, 0, 0];
  return (
    <div className="relative">
      <img src={url} alt={t("documents.imageAlt")} className="w-full rounded border border-border" />
      {item.bbox && (
        <svg className="absolute inset-0 h-full w-full" viewBox="0 0 1 1" preserveAspectRatio="none" aria-hidden="true">
          <rect
            x={x0 - 0.008}
            y={y0 - 0.006}
            width={x1 - x0 + 0.016}
            height={y1 - y0 + 0.012}
            className="fill-transparent stroke-fail"
            strokeWidth={3}
            vectorEffect="non-scaling-stroke"
          />
        </svg>
      )}
    </div>
  );
}

/** A value with the characters that differ from the other document marked. */
function DiffText({ segments, fallback }: { segments?: DiffSegment[]; fallback: string }) {
  if (!segments?.length) return <span>{fallback}</span>;
  return (
    <span data-testid="diff">
      {segments.map(([op, text], i) =>
        op === "changed" ? (
          <mark key={i} className="rounded bg-fail-soft px-0.5 text-fail underline">
            {text}
          </mark>
        ) : (
          <span key={i}>{text}</span>
        ),
      )}
    </span>
  );
}

function Side({ item, title, diff }: { item: IssueRef; title: string; diff?: DiffSegment[] }) {
  const { t } = useTranslation();
  const value = formatFieldValue(item.field ?? "", item.value, t);
  return (
    <div className="space-y-2">
      <h4 className="font-medium">
        {title}: {item.doc_type ? t(`docTypes.${item.doc_type}`) : t("documents.unknownType")}
      </h4>
      <p className="text-lg">
        <DiffText segments={diff} fallback={value} />
      </p>
      {item.trust && <p className="text-sm text-muted-foreground">{t(`consistency.trust.${item.trust}`)}</p>}
      <HighlightedPage item={item} />
    </div>
  );
}

function issueText(issue: ConsistencyIssue, t: ReturnType<typeof useTranslation>["t"]): string {
  const doc = issue.documents[0];
  return t(`consistency.codes.${issue.code}`, {
    field: issue.field ? t(`fields.${issue.field}`) : "",
    document: doc?.doc_type ? t(`docTypes.${doc.doc_type}`) : t("documents.unknownType"),
    reference: issue.reference?.doc_type ? t(`docTypes.${issue.reference.doc_type}`) : "",
    missing: issue.detail.doc_type ? t(`docTypes.${issue.detail.doc_type}`) : "",
    found: issue.detail.found ?? "",
    allowed: (issue.detail.allowed ?? []).join(", "),
  });
}

function IssueRow({ issue }: { issue: ConsistencyIssue }) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  const doc = issue.documents[0];
  const comparable = issue.reference !== null && doc !== undefined;
  return (
    <li className="space-y-3 border-b border-border py-3 last:border-0" data-code={issue.code}>
      <div className="flex flex-wrap items-center gap-3">
        <StatusBadge status={issue.severity} label={t(`consistency.severity.${issue.severity}`)} />
        <span className="flex-1">{issueText(issue, t)}</span>
        {comparable && (
          <Button variant="outline" aria-expanded={open} onClick={() => setOpen((o) => !o)}>
            {open ? t("consistency.hide") : t("consistency.compare")}
          </Button>
        )}
      </div>
      {issue.detail.reason === "spelling" || issue.detail.reason === "initials" ? (
        <p className="text-sm text-muted-foreground">{t("consistency.affidavitHint")}</p>
      ) : null}
      {open && comparable && issue.reference && doc && (
        <div className="grid gap-4 md:grid-cols-2" data-testid="side-by-side">
          <Side item={issue.reference} title={t("consistency.reference")} diff={issue.detail.diff_reference} />
          <Side item={doc} title={t("consistency.thisDocument")} diff={issue.detail.diff_document} />
        </div>
      )}
    </li>
  );
}

export function ConsistencyPanel({ enabled = true }: { enabled?: boolean }) {
  const { t } = useTranslation();
  const report = useConsistency(enabled);
  if (!enabled) return null;
  if (report.isLoading) return <p aria-busy="true">{t("common.loading")}</p>;
  if (report.error || !report.data) return <FormError error={report.error} />;

  const issues = report.data.issues;
  return (
    <Card>
      <CardTitle>{t("consistency.title")}</CardTitle>
      <p className="text-muted-foreground">{t("consistency.intro")}</p>
      {issues.length === 0 ? (
        <div className="mt-3">
          <StatusBadge status="ok" label={t("consistency.allGood")} />
        </div>
      ) : (
        <ul className="mt-2" aria-label={t("consistency.title")}>
          {issues.map((issue, i) => (
            <IssueRow key={`${issue.code}-${i}`} issue={issue} />
          ))}
        </ul>
      )}
    </Card>
  );
}
