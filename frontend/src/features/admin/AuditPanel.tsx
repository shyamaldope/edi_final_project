/**
 * Scheme audit (journey v2, J1). Shows the owner where the risk is across all published
 * real schemes: rules without quotes, missing level conditions, partly checked GRs,
 * conflicts, manual checks and sign-off status. Read-only: nothing here changes a rule.
 * The same report is written to docs/audits/SCHEME_AUDIT.md by scripts/audit_schemes.py.
 */
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { FormError } from "@/components/FormError";
import { Card } from "@/components/ui/card";
import { cn } from "@/lib/utils";

import { type AuditSeverity, useSchemeAudit } from "./api";

const SEVERITY_CLASS: Record<AuditSeverity, string> = {
  high: "text-fail",
  medium: "text-warn",
  info: "text-muted-foreground",
};

export function AuditPanel() {
  const { t } = useTranslation();
  const audit = useSchemeAudit();
  // Show only schemes with this finding ("" = all schemes).
  const [only, setOnly] = useState("");
  if (audit.isLoading) return <p aria-busy="true">{t("common.loading")}</p>;
  if (audit.error || !audit.data) return <FormError error={audit.error} />;
  const report = audit.data;
  const severityOf: Record<string, AuditSeverity> = {};
  for (const s of report.schemes) for (const f of s.findings) severityOf[f.code] = f.severity;
  const sev = (code: string): AuditSeverity => severityOf[code] ?? "info";
  const rank = (code: string) => ["high", "medium", "info"].indexOf(sev(code));
  const codes = Object.keys(report.counts).sort((a, b) => rank(a) - rank(b) || a.localeCompare(b));
  const shown = only ? report.schemes.filter((s) => s.findings.some((f) => f.code === only)) : report.schemes;

  return (
    <div className="space-y-4">
      <Card>
        <h2 className="text-lg font-semibold">{t("admin.audit.title")}</h2>
        <p className="mt-1 text-sm text-muted-foreground">
          {t("admin.audit.intro", { count: report.schemes.length, date: report.generated_on })}
        </p>
        <p className="mt-1 text-sm text-muted-foreground">
          {t("admin.audit.sourcesChecked", { count: report.sources_checked })}
        </p>
        <table className="data-table mt-3">
          <thead>
            <tr>
              <th>{t("admin.audit.finding")}</th>
              <th>{t("admin.audit.severityLabel")}</th>
              <th>{t("admin.audit.schemes")}</th>
            </tr>
          </thead>
          <tbody>
            {codes.map((code) => (
              <tr key={code}>
                <td>
                  <button
                    type="button"
                    className={cn("text-left underline-offset-2 hover:underline", only === code && "font-semibold")}
                    aria-pressed={only === code}
                    onClick={() => setOnly(only === code ? "" : code)}
                  >
                    {t(`admin.audit.codes.${code}`, code)}
                  </button>
                </td>
                <td className={SEVERITY_CLASS[sev(code)]}>{t(`admin.audit.severity.${sev(code)}`)}</td>
                <td>
                  {report.counts[code]} / {report.schemes.length}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        {only && (
          <p className="mt-2 text-sm">
            {t("admin.audit.filtered", { count: shown.length })}{" "}
            <button type="button" className="text-primary underline" onClick={() => setOnly("")}>
              {t("admin.audit.showAll")}
            </button>
          </p>
        )}
      </Card>
      <ul className="space-y-2">
        {shown.map((s) => (
          <li key={s.scheme_id}>
            <Card className="py-3">
              <details>
                <summary className="cursor-pointer">
                  <span className="font-medium">{s.name}</span>{" "}
                  <span className="text-sm text-muted-foreground">
                    {s.scheme_id} · {s.portal ?? "–"} ·{" "}
                    {s.reviewed_by && s.reviewed_on
                      ? t("results.rulesReviewed", { name: s.reviewed_by, date: s.reviewed_on })
                      : t("results.rulesNotReviewed")}
                  </span>
                </summary>
                <p className="mt-2 text-sm text-muted-foreground">
                  {t("admin.audit.ruleCounts", { rules: s.rules, manual: s.unmapped })}
                </p>
                <ul className="mt-2 space-y-1 text-sm">
                  {s.findings.map((f, i) => (
                    <li key={`${f.code}-${i}`}>
                      <span className={cn("font-medium", SEVERITY_CLASS[f.severity])}>
                        {t(`admin.audit.codes.${f.code}`, f.code)}
                      </span>
                      : {f.detail}
                    </li>
                  ))}
                </ul>
              </details>
            </Card>
          </li>
        ))}
      </ul>
    </div>
  );
}
