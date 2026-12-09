/**
 * One published scheme in plain words: benefit (only if verified), who can apply (the
 * published rules, each with its GR quote), documents and their validity, conditions to
 * check manually, the official page, and the student's own rule-engine status.
 * Nothing here is computed by AI; it is the reviewed, published rule data.
 */
import {
  AlertTriangle,
  ArrowLeft,
  BadgeCheck,
  ExternalLink,
  FileCheck2,
  ListChecks,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import { Link, useParams } from "react-router-dom";

import { StatusBadge } from "@/components/StatusBadge";
import { FormError } from "@/components/FormError";
import { PageHeader } from "@/components/PageHeader";
import { LinkButton } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { STATUS_BADGE, schemeName, useResults } from "@/features/results/api";
import { TraceTree } from "@/features/results/TraceTree";
import {
  useScheme,
  useSchemeAlerts,
  verifiedAmount,
} from "@/features/schemes/api";
import { RuleTree } from "@/features/schemes/RuleTree";
import { STATUS_STYLE } from "@/features/schemes/status";
import { cn } from "@/lib/utils";
import type { Verification } from "@/features/admin/api";
import { RulesReviewLabel } from "@/features/results/RulesReviewLabel";

export function SchemeDetailPage() {
  const { schemeId = "" } = useParams();
  const { t, i18n } = useTranslation();
  const scheme = useScheme(schemeId);
  const results = useResults();
  const alerts = useSchemeAlerts(schemeId);

  if (scheme.isLoading) return <p aria-busy="true">{t("common.loading")}</p>;
  if (scheme.error || !scheme.data)
    return (
      <div className="space-y-4">
        <FormError error={scheme.error} />
        <Link to="/student/schemes" className="text-primary underline">
          {t("schemes.back")}
        </Link>
      </div>
    );
  const s = scheme.data;
  const mine = results.data?.results?.find((r) => r.scheme_id === s.scheme_id);
  const amount = verifiedAmount(s.benefit);
  const lang = i18n.language as "en" | "mr" | "hi";
  const isGeneralPortal =
    Boolean(s.official_link) &&
    ["https://scholarships.gov.in", "https://mahadbt.maharashtra.gov.in"].includes(
      (s.official_link ?? "").replace(/\/+$/, "").toLowerCase(),
    );
  const docStatusByType = new Map((mine?.document_checks ?? []).map((d) => [d.type, d]));
  const docTone: Record<string, "ok" | "warn" | "fail"> = {
    ok: "ok",
    warning: "warn",
    not_provided: "warn",
    invalid: "fail",
    missing: "fail",
  };

  return (
    <div className="space-y-6">
      <Link
        to="/student/schemes"
        className="inline-flex items-center gap-1 text-sm text-primary hover:underline"
      >
        <ArrowLeft aria-hidden="true" className="h-4 w-4" />
        {t("schemes.back")}
      </Link>
      <PageHeader
        eyebrow={[
          s.department,
          s.synthetic ? t("adminSchemes.synthetic") : null,
          `v${s.version}`,
        ]
          .filter(Boolean)
          .join(" · ")}
        title={schemeName(s.name, i18n.language)}
        description={s.benefit.description[lang] ?? s.benefit.description.en}
        actions={
          <div className="flex flex-wrap items-center gap-3">
            {s.official_link && (
              <a
                href={s.official_link}
                target="_blank"
                rel="noreferrer"
                className="inline-flex min-h-11 items-center gap-1 font-medium text-primary underline"
              >
                {isGeneralPortal ? t("results.portalGeneral") : t("schemes.portalLink")}{" "}
                <ExternalLink aria-hidden="true" className="h-4 w-4" />
              </a>
            )}
            <LinkButton to={`/student/apply/${s.scheme_id}`}>
              {t("results.prepareApplication")}
            </LinkButton>
          </div>
        }
      />
      {(alerts.data ?? []).map((a) => (
        <p
          key={a.detected_at}
          role="alert"
          className="flex gap-2 rounded-lg bg-warn-soft p-3 text-sm text-warn"
        >
          <AlertTriangle aria-hidden="true" className="h-5 w-5 shrink-0" />
          {t("schemesX.alert", { date: a.detected_at.slice(0, 10) })}
        </p>
      ))}

      <div className="grid gap-4 md:grid-cols-3">
        <Card className="p-4">
          <p className="eyebrow">{t("schemes.benefit")}</p>
          <p className="mt-1 text-xl font-bold">
            {amount !== null
              ? `₹${amount.toLocaleString("en-IN")}`
              : t("adminSchemes.amountUnverified")}
          </p>
        </Card>
        <Card className="p-4">
          <p className="eyebrow">{t("schemes.window")}</p>
          <p className="mt-1 font-semibold">
            {s.application_window.start && s.application_window.end
              ? `${s.application_window.start} – ${s.application_window.end}`
              : t("schemes.windowUnknown")}
          </p>
        </Card>
        <Card className="p-4">
          <p className="eyebrow">{t("schemes.yourStatus")}</p>
          {mine ? (
            <div className="mt-1 flex flex-wrap items-center gap-2">
              <span
                className={cn(
                  "rounded-full border px-2 py-0.5 text-sm font-semibold",
                  STATUS_STYLE[mine.status],
                )}
              >
                {t(`results.status.${mine.status}`)}
              </span>
              <Link
                to="/student/results"
                className="text-sm text-primary underline"
              >
                {t("schemes.seeWhy")}
              </Link>
            </div>
          ) : (
            <p className="mt-1 text-sm text-muted-foreground">
              {results.isLoading ? t("common.loading") : t("schemes.noStatus")}
            </p>
          )}
        </Card>
      </div>

      <div className="grid gap-6 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <h2 className="mb-4 flex items-center gap-2 text-lg font-semibold">
            <ListChecks aria-hidden="true" className="h-5 w-5 text-primary" />
            {t("schemes.whoCanApply")}
          </h2>
          <RuleTree node={s.criteria} />
          {mine?.trace && (
            <div className="mt-6 border-t border-border pt-4">
              <h3 className="mb-2 flex items-center gap-2 font-semibold">
                {t("schemes.yourMatch")}
                <StatusBadge
                  status={STATUS_BADGE[mine.status]}
                  label={t(`results.status.${mine.status}`)}
                />
              </h3>
              <ul>
                <TraceTree node={mine.trace} />
              </ul>
            </div>
          )}
          {s.unmapped_conditions.length > 0 && (
            <div className="mt-6 rounded-lg bg-warn-soft p-4">
              <h3 className="font-semibold text-warn">
                {t("results.checkManually")}
              </h3>
              <ul className="mt-2 list-disc space-y-1 pl-5 text-sm">
                {s.unmapped_conditions.map((c) => (
                  <li key={c.text}>{c.text}</li>
                ))}
              </ul>
            </div>
          )}
        </Card>
        <Card>
          <h2 className="mb-4 flex items-center gap-2 text-lg font-semibold">
            <FileCheck2 aria-hidden="true" className="h-5 w-5 text-primary" />
            {t("schemes.documents")}
          </h2>
          <ul className="space-y-3">
            {s.required_documents.map((d) => {
              const check = docStatusByType.get(d.type);
              return (
                <li key={d.type} className="rounded-lg border border-border p-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <p className="font-medium">
                      {t(`docTypes.${d.type}`, d.type)}{" "}
                      <span className="text-xs text-muted-foreground">
                        (
                        {d.mandatory
                          ? t("checklist.mandatory")
                          : t("checklist.optional")}
                        )
                      </span>
                    </p>
                    {check && (
                      <StatusBadge
                        status={docTone[check.status] ?? "warn"}
                        label={t(`results.docStatus.${check.status}`)}
                      />
                    )}
                  </div>
                  {d.validity?.financial_year &&
                    d.validity.financial_year !== "any" && (
                      <p className="text-sm text-muted-foreground">
                        {t(`schemes.fy.${d.validity.financial_year}`)}
                      </p>
                    )}
                  {d.note && (
                    <p className="text-sm text-muted-foreground">{d.note}</p>
                  )}
                </li>
              );
            })}
          </ul>
          <LinkButton
            to={`/student?scheme=${encodeURIComponent(s.scheme_id)}#checklist`}
            variant="outline"
            className="mt-4 w-full"
          >
            {t("schemes.toChecklist")}
          </LinkButton>
        </Card>
      </div>
      <Card>
        <h2 className="mb-3 flex items-center gap-2 text-lg font-semibold">
          <BadgeCheck aria-hidden="true" className="h-5 w-5 text-primary" />
          {t("schemesX.verification")}
        </h2>
        <dl className="grid gap-3 text-sm sm:grid-cols-3">
          <div>
            <dt className="text-muted-foreground">
              {t("schemesX.lastVerified")}
            </dt>
            <dd className="font-medium">
              {s.verification.last_verified ?? "–"}
            </dd>
          </div>
          <div>
            <dt className="text-muted-foreground">{t("schemes.sources")}</dt>
            <dd className="font-medium">
              {s.verification.source_kind
                ? t(`schemesX.sourceKind.${s.verification.source_kind}`)
                : "–"}
            </dd>
          </div>
          <div>
            <dt className="text-muted-foreground">
              {t("schemesX.rulesVersion")}
            </dt>
            <dd className="font-medium">v{s.version}</dd>
          </div>
        </dl>
        <div className="mt-3">
          <RulesReviewLabel
            review={{
              reviewed_by: s.verification.reviewed_by ?? null,
              reviewed_on: s.verification.reviewed_on ?? null,
            }}
          />
        </div>
        {!s.synthetic && <GrReview v={s.verification} />}
        {s.sources.length > 0 && (
          <div className="mt-4 border-t border-border pt-3">
            <h3 className="mb-2 text-sm font-semibold">{t("schemes.guidelinesList")}</h3>
            <ul className="space-y-1 text-sm">
              {s.sources.map((src) => (
                <li key={src.doc_id}>
                  {src.url ? (
                    <a
                      href={src.url}
                      target="_blank"
                      rel="noreferrer"
                      className="inline-flex items-center gap-1 text-primary underline"
                    >
                      {src.title ?? src.doc_id}{" "}
                      <ExternalLink aria-hidden="true" className="h-3 w-3" />
                    </a>
                  ) : (
                    (src.title ?? src.doc_id)
                  )}
                </li>
              ))}
            </ul>
          </div>
        )}
        {isGeneralPortal && (
          <p className="mt-3 rounded-md bg-warn-soft p-2 text-sm text-warn">
            {t("schemes.generalPortalNote")}
          </p>
        )}
      </Card>
    </div>
  );
}

/** What the GR cross-check found: review level, lifecycle warning, GR pages read, open issues. */
function GrReview({ v }: { v: Verification }) {
  const { t } = useTranslation();
  const level = v.review_level ?? (v.gr_cross_checked ? "gr_checked" : "portal_only");
  const lifecycle = v.lifecycle ?? "active";
  return (
    <div className="mt-3 space-y-2 text-sm">
      <p className={level === "gr_checked" ? "text-muted-foreground" : "text-warn"}>
        <span className="font-medium">{t("schemesX.reviewLevel")}:</span>{" "}
        {t(`schemesX.reviewLevels.${level}`)}
      </p>
      {lifecycle !== "active" && (
        <p role="alert" className="font-medium text-warn">
          {t(`schemesX.lifecycle.${lifecycle}`)}
        </p>
      )}
      {v.gr_refs && v.gr_refs.length > 0 && (
        <div>
          <p className="font-medium">{t("schemesX.grPagesRead")}</p>
          <ul className="list-inside list-disc">
            {v.gr_refs.map((ref) => (
              <li key={ref.doc_id}>
                {ref.url ? (
                  <a href={ref.url} target="_blank" rel="noreferrer" className="text-primary underline">
                    {ref.doc_id}
                  </a>
                ) : (
                  ref.doc_id
                )}
                {ref.pages ? ` · ${t("schemesX.pages")} ${ref.pages}` : ""}
                {ref.effective_from ? ` · ${t("schemesX.effectiveFrom")} ${ref.effective_from}` : ""}
              </li>
            ))}
          </ul>
        </div>
      )}
      {v.open_issues && v.open_issues.length > 0 && (
        <div>
          <p className="font-medium text-warn">{t("schemesX.openIssues")}</p>
          {/* The issues are written in English in gr_review.yaml (they quote the GR). */}
          <ul className="list-inside list-disc" lang="en">
            {v.open_issues.map((issue) => (
              <li key={issue}>{issue}</li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}
