/** One scheme's result: status, provider, benefit (from the GR) & window, what it is based on, and clear next actions. */
import { ExternalLink, FileText } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";

import { type Status, StatusBadge } from "@/components/StatusBadge";
import { Button, LinkButton } from "@/components/ui/button";
import { Card } from "@/components/ui/card";

import { STATUS_BADGE, type SchemeResult, resultBucket, schemeName } from "./api";
import { type RulesReview, RulesReviewLabel } from "./RulesReviewLabel";
import { TraceTree } from "./TraceTree";
import { basedOn } from "./valueStatus";

const DOC_STATUS: Record<string, Status> = {
  ok: "ok",
  warning: "warn",
  not_provided: "warn",
  invalid: "fail",
  missing: "fail",
};

export function SchemeCard({
  result,
  prepStatus,
  review,
}: {
  result: SchemeResult;
  prepStatus?: string;
  review?: RulesReview;
}) {
  const { t, i18n } = useTranslation();
  const [open, setOpen] = useState(false);
  const bucket = resultBucket(result);
  const badgeLabel =
    bucket === "eligible_auto"
      ? t("results.eligibleAuto")
      : bucket === "eligible_manual" && result.status === "ELIGIBLE"
        ? t("results.eligibleManual")
        : t(`results.status.${result.status}`);
  const badgeTone: Status =
    bucket === "eligible_auto"
      ? "ok"
      : bucket === "eligible_manual"
        ? "warn"
        : STATUS_BADGE[result.status];

  const winStart = result.application_window?.start;
  const winEnd = result.application_window?.end;
  const firstGuideline = result.guideline_urls?.find((g) => g.url);

  return (
    <Card className="space-y-3" data-testid={`scheme-${result.scheme_id}`}>
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <h3 className="text-lg font-semibold">
            <Link to={`/student/schemes/${result.scheme_id}`} className="hover:underline">
              {schemeName(result.scheme_name, i18n.language)}
            </Link>
          </h3>
          <p className="text-sm text-muted-foreground">
            {[result.department, result.portal, result.synthetic ? t("results.synthetic") : null]
              .filter(Boolean)
              .join(" · ")}
          </p>
          <RulesReviewLabel review={review} />
          <p className="text-xs text-muted-foreground" data-testid="based-on">
            {t(`results.basedOn.${basedOn(result)}`)}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {prepStatus && prepStatus !== "not_started" && (
            <span className="rounded-full border border-border bg-muted px-2.5 py-0.5 text-xs font-medium">
              {t(`apply.prepStatus.${prepStatus}`, prepStatus)}
            </span>
          )}
          <StatusBadge status={badgeTone} label={badgeLabel} />
        </div>
      </div>

      <div className="flex flex-wrap gap-x-6 gap-y-1 text-sm">
        <span className="font-medium">
          {result.benefit_amount !== null
            ? t("results.benefit", {
                amount: `₹${result.benefit_amount.toLocaleString("en-IN")}`,
              })
            : t("results.amountNotAvailable")}
        </span>
        <span className="text-muted-foreground">
          {winStart && winEnd
            ? t("results.windowDates", { start: winStart, end: winEnd })
            : t("results.windowNotPublished")}
        </span>
      </div>

      {result.missing_fields.length > 0 && (
        <p className="text-sm">
          {t("results.missing", {
            fields: result.missing_fields.map((f) => t(`fields.${f}`, f)).join(", "),
          })}
        </p>
      )}
      {result.unmapped_conditions.length > 0 && (
        // Folded: the official wording can be long; one line until the student opens it.
        <details className="rounded-md bg-warn-soft p-2 text-sm text-warn">
          <summary className="cursor-pointer font-medium">
            {t("results.checkManually")} ({result.unmapped_conditions.length})
          </summary>
          <ul className="mt-1 list-disc pl-5">
            {result.unmapped_conditions.map((c) => (
              <li key={c.text}>{c.text}</li>
            ))}
          </ul>
        </details>
      )}

      <div className="flex flex-wrap items-center gap-2 pt-1">
        <LinkButton to={`/student/apply/${result.scheme_id}`}>
          {t("results.prepareApplication")}
        </LinkButton>
        <LinkButton variant="outline" to={`/student/schemes/${result.scheme_id}`}>
          {t("results.viewDetails")}
        </LinkButton>
        <Button variant="outline" aria-expanded={open} onClick={() => setOpen((o) => !o)}>
          {open ? t("results.hideWhy") : t("results.why")}
        </Button>
        {result.document_checks.length > 0 && (
          <Link
            className="inline-flex min-h-11 items-center px-2 text-sm font-medium text-primary underline"
            to={`/student?scheme=${encodeURIComponent(result.scheme_id)}#checklist`}
          >
            {t("results.prepareDocuments")}
          </Link>
        )}
        {firstGuideline?.url && (
          <a
            className="inline-flex min-h-11 items-center gap-1 px-2 text-sm text-primary underline"
            href={firstGuideline.url}
            target="_blank"
            rel="noreferrer"
          >
            <FileText aria-hidden="true" className="h-3.5 w-3.5" />
            {t("results.guidelines")}
          </a>
        )}
        {result.official_link && (
          <a
            className="inline-flex min-h-11 items-center gap-1 px-2 text-sm underline"
            href={result.official_link}
            target="_blank"
            rel="noreferrer"
          >
            {result.official_link_is_general
              ? t("results.portalGeneral")
              : t("results.officialLink")}
            <ExternalLink aria-hidden="true" className="h-3.5 w-3.5" />
          </a>
        )}
      </div>

      {open && (
        <div className="space-y-4 border-t border-border pt-3">
          <div>
            <h4 className="font-medium">{t("results.rules")}</h4>
            <ul className="mt-1">
              <TraceTree node={result.trace} />
            </ul>
          </div>
          <div>
            <h4 className="font-medium">{t("results.documents")}</h4>
            <ul className="mt-1 space-y-2">
              {result.document_checks.map((check) => (
                <li key={check.type} className="flex flex-wrap items-center gap-2">
                  <StatusBadge
                    status={DOC_STATUS[check.status] ?? "warn"}
                    label={t(`results.docStatus.${check.status}`)}
                  />
                  <span>{t(`docTypes.${check.type}`)}</span>
                  {check.issues.map((i) => (
                    <span key={i.code} className="text-sm text-muted-foreground">
                      · {t(`results.issueShort.${i.code}`, i.code)}
                    </span>
                  ))}
                </li>
              ))}
            </ul>
          </div>
        </div>
      )}
    </Card>
  );
}
