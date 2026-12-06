/**
 * What-if simulator (SPEC F8). The same rule engine re-runs on a SIMULATED copy
 * of the profile on the server; nothing is saved. Clearly labelled as a simulation.
 */
import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";

import { StatusBadge } from "@/components/StatusBadge";
import { Card, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";

import { STATUS_BADGE, type SchemeResult, type WhatIfRequest, schemeName, useWhatIf } from "./api";

const MAX_INCOME = 1500000;

export function WhatIfPanel({ results, hasValidity }: { results: SchemeResult[]; hasValidity: boolean }) {
  const { t, i18n } = useTranslation();
  const whatIf = useWhatIf();
  const [useIncome, setUseIncome] = useState(false);
  const [income, setIncome] = useState(300000);
  const [validity, setValidity] = useState(false);
  const [nextYear, setNextYear] = useState(false);
  const [marks, setMarks] = useState("");

  const { mutate } = whatIf;
  useEffect(() => {
    const body: WhatIfRequest = { values: {}, add_documents: [] };
    if (useIncome) body.values = { ...body.values, annual_family_income: income };
    if (validity) body.add_documents = ["caste_validity_certificate"];
    if (nextYear) body.values = { ...body.values, course_year: 2 };
    if (marks !== "" && !Number.isNaN(Number(marks))) body.values = { ...body.values, previous_marks_percentage: Number(marks) };
    const empty = Object.keys(body.values ?? {}).length === 0 && (body.add_documents ?? []).length === 0;
    if (empty) return;
    const timer = setTimeout(() => mutate(body), 200); // wait until the slider stops
    return () => clearTimeout(timer);
  }, [useIncome, income, validity, nextYear, marks, mutate]);

  const names = Object.fromEntries(results.map((r) => [r.scheme_id, schemeName(r.scheme_name, i18n.language)]));
  const changed = whatIf.data?.changes.filter((c) => c.direction !== "same") ?? [];
  const active = useIncome || validity || nextYear || marks !== "";

  return (
    <Card className="space-y-4" aria-labelledby="whatif-title">
      <CardTitle id="whatif-title">{t("whatIf.title")}</CardTitle>
      <p className="rounded-md bg-warn-soft p-2 font-medium text-warn" data-testid="simulation-label">
        {t("whatIf.label")}
      </p>
      <div className="space-y-2">
        <label className="flex items-center gap-2">
          <input type="checkbox" className="h-5 w-5" checked={useIncome} onChange={(e) => setUseIncome(e.target.checked)} />
          {t("whatIf.income", { amount: `₹${income.toLocaleString("en-IN")}` })}
        </label>
        <input
          type="range"
          className="w-full"
          min={0}
          max={MAX_INCOME}
          step={10000}
          value={income}
          disabled={!useIncome}
          aria-label={t("fields.annual_family_income")}
          onChange={(e) => setIncome(Number(e.target.value))}
        />
      </div>
      {!hasValidity && (
        <label className="flex items-center gap-2">
          <input type="checkbox" className="h-5 w-5" checked={validity} onChange={(e) => setValidity(e.target.checked)} />
          {t("whatIf.validity")}
        </label>
      )}
      <label className="flex items-center gap-2">
        <input type="checkbox" className="h-5 w-5" checked={nextYear} onChange={(e) => setNextYear(e.target.checked)} />
        {t("whatIf.nextYear")}
      </label>
      <label className="block max-w-xs">
        <span className="text-sm">{t("whatIf.marks")}</span>
        <Input type="number" min={0} max={100} value={marks} onChange={(e) => setMarks(e.target.value)} />
      </label>

      {active && whatIf.isPending && <p aria-busy="true">{t("common.loading")}</p>}
      {active && whatIf.isError && <p role="alert">{t("errors.generic")}</p>}
      {active && whatIf.data && (
        <div aria-live="polite" data-testid="whatif-result">
          {changed.length === 0 ? (
            <p>{t("whatIf.noChange")}</p>
          ) : (
            <ul className="space-y-2">
              {changed.map((c) => (
                <li key={c.scheme_id} className="flex flex-wrap items-center gap-2">
                  <span className="font-medium">{names[c.scheme_id] ?? c.scheme_id}:</span>
                  <StatusBadge status={STATUS_BADGE[c.before]} label={t(`results.status.${c.before}`)} />
                  <span aria-hidden="true">→</span>
                  <StatusBadge status={STATUS_BADGE[c.after]} label={t(`results.status.${c.after}`)} />
                  <span className="sr-only">{t(`whatIf.${c.direction}`)}</span>
                </li>
              ))}
            </ul>
          )}
          <p className="mt-2 text-sm text-muted-foreground">{t("whatIf.time", { ms: whatIf.data.elapsed_ms })}</p>
        </div>
      )}
    </Card>
  );
}
