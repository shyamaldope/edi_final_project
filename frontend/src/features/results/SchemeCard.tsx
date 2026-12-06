/** One scheme's result: status, benefit (verified only), why (trace), documents. */
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { type Status, StatusBadge } from "@/components/StatusBadge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";

import { STATUS_BADGE, type SchemeResult, schemeName } from "./api";
import { TraceTree } from "./TraceTree";

const DOC_STATUS: Record<string, Status> = {
  ok: "ok",
  warning: "warn",
  not_provided: "warn",
  invalid: "fail",
  missing: "fail",
};

export function SchemeCard({ result }: { result: SchemeResult }) {
  const { t, i18n } = useTranslation();
  const [open, setOpen] = useState(false);
  return (
    <Card className="space-y-3" data-testid={`scheme-${result.scheme_id}`}>
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <h3 className="text-lg font-semibold">{schemeName(result.scheme_name, i18n.language)}</h3>
          {result.synthetic && <p className="text-sm text-muted-foreground">{t("results.synthetic")}</p>}
        </div>
        <StatusBadge status={STATUS_BADGE[result.status]} label={t(`results.status.${result.status}`)} />
      </div>
      <p className="text-sm">
        {result.benefit_amount !== null
          ? t("results.benefit", { amount: `₹${result.benefit_amount.toLocaleString("en-IN")}` })
          : t("results.amountNotAvailable")}
      </p>
      {result.missing_fields.length > 0 && (
        <p className="text-sm">
          {t("results.missing", { fields: result.missing_fields.map((f) => t(`fields.${f}`, f)).join(", ") })}
        </p>
      )}
      {result.unmapped_conditions.length > 0 && (
        <div className="rounded-md bg-warn-soft p-2 text-sm text-warn">
          <p className="font-medium">{t("results.checkManually")}</p>
          <ul className="list-disc pl-5">
            {result.unmapped_conditions.map((c) => (
              <li key={c.text}>{c.text}</li>
            ))}
          </ul>
        </div>
      )}
      <div className="flex flex-wrap gap-2">
        <Button variant="outline" aria-expanded={open} onClick={() => setOpen((o) => !o)}>
          {open ? t("results.hideWhy") : t("results.why")}
        </Button>
        {result.official_link && (
          <a className="inline-flex min-h-11 items-center underline" href={result.official_link} target="_blank" rel="noreferrer">
            {t("results.officialLink")}
          </a>
        )}
      </div>
      {open && (
        <div className="space-y-4">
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
                  <StatusBadge status={DOC_STATUS[check.status] ?? "warn"} label={t(`results.docStatus.${check.status}`)} />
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
